"""
WhatsApp message generation and dispatch (console-log simulation).

When WHATSAPP_MODE is set to "live" in .env, this module can be extended
to call the Meta Cloud API. For now, all messages are printed to the terminal.
"""

from datetime import datetime
from zoneinfo import ZoneInfo
from backend.email_service import send_appointment_confirmation, send_appointment_reminder

def _format_dt_local(dt: datetime, timezone: str) -> tuple[str, str]:
    """Convert a datetime to the patient's local timezone and return (date_str, time_str)."""
    try:
        tz = ZoneInfo(timezone)
    except (KeyError, Exception):
        tz = ZoneInfo("UTC")

    local_dt = dt.astimezone(tz) if dt.tzinfo else dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    date_str = local_dt.strftime("%A, %B %d, %Y")
    time_str = local_dt.strftime("%I:%M %p")
    return date_str, time_str


def send_confirmation(name: str, email: str, dt: datetime, timezone: str, title: str = "", phone: str = "") -> str:
    """
    Send an appointment confirmation message via Email.
    """
    date_str, time_str = _format_dt_local(dt, timezone)
    dt_str = f"{date_str} at {time_str}"
    
    send_appointment_confirmation(email, name, title, dt_str, phone)
    return "Sent"


def send_reminder(name: str, email: str, dt: datetime, timezone: str, title: str = "", phone: str = "") -> str:
    """
    Send an appointment reminder message (~1 hour before) via Email.
    """
    date_str, time_str = _format_dt_local(dt, timezone)
    dt_str = f"{date_str} at {time_str}"
    
    send_appointment_reminder(email, name, title, dt_str, phone)
    return "Sent"


# ── Bulk Import Threshold ──────────────────────────────────────────────
BULK_THRESHOLD = 5


def send_bulk_confirmation(email: str, events: list[dict], timezone: str) -> str:
    """
    Send a single consolidated confirmation for bulk imports (>= BULK_THRESHOLD events).
    """
    total = len(events)
    # Build event summary lines
    lines = []
    for evt in events[:5]:
        dt = evt["appointment_dt"]
        if isinstance(dt, str):
            from dateutil.parser import parse as parse_dt
            dt = parse_dt(dt)
        date_str, time_str = _format_dt_local(dt, timezone)
        
        name = evt.get("customer_name", "Unknown")
        title = evt.get("title", "")
        evt_title = f" ({title})" if title else ""
        lines.append(f"<li>{name}{evt_title} -- {date_str} at {time_str}</li>")

    event_list = "".join(lines)
    remaining = total - 5
    more_text = f"<li>... and {remaining} more</li>" if remaining > 0 else ""

    try:
        from email.mime.text import MIMEText
        from email.mime.multipart import MIMEMultipart
        import smtplib
        import os
        from dotenv import load_dotenv

        load_dotenv()
        SMTP_EMAIL = os.getenv("SMTP_EMAIL")
        SMTP_APP_PASSWORD = os.getenv("SMTP_APP_PASSWORD")

        if not SMTP_EMAIL or not SMTP_APP_PASSWORD or not email:
            return "simulated"

        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"{total} Appointments Confirmed"
        msg["From"] = SMTP_EMAIL
        msg["To"] = email

        html_content = f"""
        <html>
            <body style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #eee; border-radius: 8px;">
                    <h2 style="color: #25D366; text-align: center;">Bulk Appointments Confirmed!</h2>
                    <p>Hi,</p>
                    <p>{total} new appointments have been scheduled:</p>
                    <ul>
                        {event_list}
                        {more_text}
                    </ul>
                    <p>We'll send you reminders 1 hour before each.</p>
                </div>
            </body>
        </html>
        """
        msg.attach(MIMEText(html_content, "html"))
        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
        server.sendmail(SMTP_EMAIL, email, msg.as_string())
        server.quit()
        print(f"\033[92m[Email Service] Bulk Confirmation sent to {email}\033[0m")
    except Exception as e:
        print(f"\033[91m[Email Service] Error sending to {email}: {e}\033[0m")

    return "Sent"
