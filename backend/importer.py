"""
ICS and CSV file parser for importing events from external calendar apps.

Supports:
- ICS/iCal (.ics) — Google Calendar, Apple Calendar, Outlook exports
- CSV (.csv) — spreadsheet exports with auto-detected column headers
"""

import csv
import io
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from icalendar import Calendar
from dateutil.parser import parse as parse_dt, ParserError


# ── Column Header Aliases for CSV Auto-Detection ──────────────────────
# Maps our target fields to lists of common header names (lowercase)
COLUMN_ALIASES = {
    "customer_name": [
        "name", "patient", "patient_name", "customer_name", "client", "contact",
        "attendee", "customer", "person", "who", "summary", "event", "subject",
    ],
    "customer_email": [
        "email", "email_address", "customer_email", "mail", "contact_email",
    ],
    "title": [
        "title", "purpose", "reason", "type", "appointment_title", "event_title",
    ],
    "duration": [
        "duration", "length", "mins", "minutes", "duration_minutes",
    ],
    "location": [
        "location", "place", "link", "meeting_link", "zoom", "where",
    ],
    "staff": [
        "staff", "host", "assigned", "assigned_to", "assigned_staff", "provider", "doctor",
    ],
    "phone": [
        "phone", "mobile", "cell", "tel", "telephone",
        "whatsapp", "number", "phone_number", "contact_number",
    ],
    "appointment_dt": [
        "date", "datetime", "date_time", "time", "start", "start_date",
        "start_time", "scheduled", "when", "due", "appointment_dt",
        "appointment_date", "event_date", "event_time",
    ],
    "timezone": [
        "timezone", "tz", "time_zone", "zone",
    ],
    "notes": [
        "notes", "description", "details", "memo", "comments",
        "body", "info", "remark", "remarks",
    ],
}


@dataclass
class ParseResult:
    """Result of parsing an uploaded file."""
    events: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    column_mapping: dict = field(default_factory=dict)  # CSV only: header -> field
    total_raw: int = 0


def _normalize_header(header: str) -> str:
    """Normalize a CSV header for matching: lowercase, strip, replace spaces/hyphens."""
    return header.strip().lower().replace(" ", "_").replace("-", "_")


def _auto_detect_columns(headers: list[str]) -> tuple[dict[str, str], list[str]]:
    """
    Auto-detect which CSV columns map to which fields.

    Returns:
        (mapping, unmatched) where mapping is {csv_header: field_name}
        and unmatched is list of CSV headers that didn't match anything.
    """
    mapping = {}
    unmatched = []
    used_fields = set()

    for header in headers:
        normalized = _normalize_header(header)
        matched = False
        for target_field, aliases in COLUMN_ALIASES.items():
            if target_field in used_fields:
                continue
            if normalized in aliases:
                mapping[header] = target_field
                used_fields.add(target_field)
                matched = True
                break
        if not matched:
            unmatched.append(header)

    return mapping, unmatched


def _parse_date_flexible(date_str: str) -> datetime | None:
    """Parse a date string flexibly using dateutil, returning None on failure."""
    if not date_str or not date_str.strip():
        return None
    try:
        return parse_dt(date_str.strip(), dayfirst=False)
    except (ParserError, ValueError, OverflowError):
        return None


# ── ICS Parser ─────────────────────────────────────────────────────────

def parse_ics(file_bytes: bytes, fallback_tz: str = "UTC") -> ParseResult:
    """
    Parse an ICS/iCal file and extract VEVENT components.

    Args:
        file_bytes: Raw bytes of the .ics file.
        fallback_tz: IANA timezone to use if event has no TZID.

    Returns:
        ParseResult with parsed events.
    """
    result = ParseResult()

    try:
        cal = Calendar.from_ical(file_bytes)
    except Exception as e:
        result.errors.append(f"Failed to parse ICS file: {e}")
        return result

    for component in cal.walk():
        if component.name != "VEVENT":
            continue

        result.total_raw += 1

        try:
            # Extract summary (event name)
            summary = str(component.get("SUMMARY", "Untitled Event")).strip()

            # Extract start datetime
            dtstart = component.get("DTSTART")
            if dtstart is None:
                result.errors.append(f"Row {result.total_raw}: Missing DTSTART, skipped.")
                continue

            dt = dtstart.dt
            # Handle date-only (no time) values
            if not isinstance(dt, datetime):
                dt = datetime.combine(dt, datetime.min.time())

            # Resolve timezone
            event_tz = fallback_tz
            if hasattr(dtstart, "params") and "TZID" in dtstart.params:
                event_tz = str(dtstart.params["TZID"])
            elif dt.tzinfo is not None:
                event_tz = str(dt.tzinfo)

            # Make timezone-aware if naive
            if dt.tzinfo is None:
                try:
                    tz = ZoneInfo(event_tz)
                except (KeyError, Exception):
                    tz = ZoneInfo("UTC")
                dt = dt.replace(tzinfo=tz)

            # Extract description (notes)
            description = str(component.get("DESCRIPTION", "")).strip()
            # Truncate long descriptions
            if len(description) > 500:
                description = description[:497] + "..."

            # Extract location
            location = str(component.get("LOCATION", "")).strip()

            result.events.append({
                "customer_name": summary,
                "phone": "",
                "appointment_dt": dt.isoformat(),
                "duration": 30,
                "title": "",
                "location": location,
                "staff": "",
                "timezone": event_tz,
                "notes": description,
                "source_format": "ics",
                "is_duplicate": False,
                "existing_id": None,
            })

        except Exception as e:
            result.errors.append(f"Event {result.total_raw}: Parse error — {e}")

    return result


# ── CSV Parser ─────────────────────────────────────────────────────────

def parse_csv(file_bytes: bytes, fallback_tz: str = "UTC") -> ParseResult:
    """
    Parse a CSV file with auto-detected column headers.

    Args:
        file_bytes: Raw bytes of the .csv file.
        fallback_tz: IANA timezone to use if no timezone column exists.

    Returns:
        ParseResult with parsed events and column mapping info.
    """
    result = ParseResult()

    try:
        text = file_bytes.decode("utf-8-sig")  # Handle BOM from Excel
    except UnicodeDecodeError:
        try:
            text = file_bytes.decode("latin-1")
        except UnicodeDecodeError:
            result.errors.append("Failed to decode CSV file. Please use UTF-8 encoding.")
            return result

    reader = csv.DictReader(io.StringIO(text))

    if not reader.fieldnames:
        result.errors.append("CSV file has no headers.")
        return result

    # Auto-detect column mapping
    mapping, unmatched = _auto_detect_columns(list(reader.fieldnames))
    result.column_mapping = mapping

    # Check for required columns
    mapped_fields = set(mapping.values())
    if "customer_name" not in mapped_fields:
        result.errors.append(
            "Could not detect a 'name' column. "
            f"Found headers: {', '.join(reader.fieldnames)}. "
            "Expected one of: " + ", ".join(COLUMN_ALIASES["customer_name"])
        )
        return result

    if "appointment_dt" not in mapped_fields:
        result.errors.append(
            "Could not detect a 'date/time' column. "
            f"Found headers: {', '.join(reader.fieldnames)}. "
            "Expected one of: " + ", ".join(COLUMN_ALIASES["appointment_dt"])
        )
        return result

    # Invert mapping: field -> csv_header
    field_to_header = {v: k for k, v in mapping.items()}

    for row_num, row in enumerate(reader, start=2):  # Row 1 is headers
        result.total_raw += 1

        try:
            # Extract name (required)
            name = row.get(field_to_header.get("customer_name", ""), "").strip()
            if not name:
                result.errors.append(f"Row {row_num}: Empty name, skipped.")
                continue

            # Extract datetime (required)
            dt_str = row.get(field_to_header.get("appointment_dt", ""), "").strip()
            dt = _parse_date_flexible(dt_str)
            if dt is None:
                result.errors.append(f"Row {row_num}: Could not parse date '{dt_str}', skipped.")
                continue

            # Extract optional fields
            phone = row.get(field_to_header.get("phone", ""), "").strip()
            
            duration_str = row.get(field_to_header.get("duration", ""), "").strip()
            duration = 30
            if duration_str.isdigit():
                duration = int(duration_str)
                
            title = row.get(field_to_header.get("title", ""), "").strip()
            location = row.get(field_to_header.get("location", ""), "").strip()
            staff = row.get(field_to_header.get("staff", ""), "").strip()
            
            timezone = row.get(field_to_header.get("timezone", ""), "").strip() or fallback_tz
            notes = row.get(field_to_header.get("notes", ""), "").strip()
            if len(notes) > 500:
                notes = notes[:497] + "..."

            # Make timezone-aware if naive
            if dt.tzinfo is None:
                try:
                    tz = ZoneInfo(timezone)
                except (KeyError, Exception):
                    tz = ZoneInfo("UTC")
                dt = dt.replace(tzinfo=tz)

            result.events.append({
                "customer_name": name,
                "phone": phone,
                "appointment_dt": dt.isoformat(),
                "duration": duration,
                "title": title,
                "location": location,
                "staff": staff,
                "timezone": timezone,
                "notes": notes,
                "source_format": "csv",
                "is_duplicate": False,
                "existing_id": None,
            })

        except Exception as e:
            result.errors.append(f"Row {row_num}: Parse error — {e}")

    return result


# ── Duplicate Detection ────────────────────────────────────────────────

def check_duplicates(
    events: list[dict],
    existing: list[dict],
    window_minutes: int = 5,
) -> list[dict]:
    """
    Flag parsed events that match existing appointments (same name + datetime within window).

    Args:
        events: Parsed event dicts from parse_ics/parse_csv.
        existing: Existing appointments from the database (dicts with 'id', 'customer_name', 'appointment_dt').
        window_minutes: Time window in minutes for considering a datetime match.

    Returns:
        The same events list with is_duplicate and existing_id set on matches.
    """
    for evt in events:
        evt_name = evt["customer_name"].strip().lower()
        evt_dt_str = evt["appointment_dt"]

        try:
            evt_dt = parse_dt(evt_dt_str) if isinstance(evt_dt_str, str) else evt_dt_str
        except Exception:
            continue

        # Make naive for comparison if needed
        if evt_dt.tzinfo:
            evt_dt_utc = evt_dt.astimezone(ZoneInfo("UTC"))
        else:
            evt_dt_utc = evt_dt.replace(tzinfo=ZoneInfo("UTC"))

        for ex in existing:
            ex_name = ex["customer_name"].strip().lower()
            ex_dt = ex["appointment_dt"]

            if isinstance(ex_dt, str):
                try:
                    ex_dt = parse_dt(ex_dt)
                except Exception:
                    continue

            if ex_dt.tzinfo:
                ex_dt_utc = ex_dt.astimezone(ZoneInfo("UTC"))
            else:
                ex_dt_utc = ex_dt.replace(tzinfo=ZoneInfo("UTC"))

            # Check name match and time window
            if evt_name == ex_name and abs((evt_dt_utc - ex_dt_utc).total_seconds()) <= window_minutes * 60:
                evt["is_duplicate"] = True
                evt["existing_id"] = ex["id"]
                break

    return events
