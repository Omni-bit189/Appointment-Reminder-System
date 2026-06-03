"""
Pydantic schemas for appointment data validation and serialization.
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class AppointmentIn(BaseModel):
    """Schema for creating a new appointment (POST request body)."""
    customer_name: str = Field(..., min_length=1, max_length=255, description="Full name of the customer")
    customer_email: str = Field(default="", max_length=255, description="Email address of the customer")
    phone: str = Field(default="", max_length=20, description="Phone number with country code")
    appointment_dt: datetime = Field(..., description="Appointment date and time (ISO 8601)")
    duration: int = Field(default=30, description="Duration of the appointment in minutes")
    title: str = Field(default="", max_length=255, description="Appointment title/purpose")
    location: str = Field(default="", max_length=255, description="Location or meeting link")
    staff: str = Field(default="", max_length=255, description="Assigned staff or host")
    timezone: str = Field(default="UTC", max_length=50, description="IANA timezone identifier (e.g. Asia/Kolkata)")
    notes: Optional[str] = Field(default="", max_length=500, description="Optional notes about the appointment")


class AppointmentOut(BaseModel):
    """Schema for returning appointment data (GET response item)."""
    id: int
    customer_name: str
    customer_email: str
    phone: str
    appointment_dt: datetime
    duration: int
    title: str
    location: str
    staff: str
    timezone: str
    notes: str
    sent_reminder: bool
    created_at: datetime


class AppointmentResponse(BaseModel):
    """Schema for the POST response after creating an appointment."""
    id: int
    message: str
    whatsapp_status: str


# ── Auth Schemas ───────────────────────────────────────────────────────

class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    full_name: str = Field(..., min_length=1, max_length=255)
    email: str = Field(..., description="Email address for login")
    phone: str = Field(..., max_length=20, description="Phone number for login/WhatsApp")
    password: str = Field(..., min_length=6)

class UserLogin(BaseModel):
    identifier: str = Field(..., description="Email or phone number")
    password: str


# ── Import Schemas ─────────────────────────────────────────────────────

class ImportPreviewItem(BaseModel):
    """A parsed event from an uploaded file, ready for preview."""
    customer_name: str
    customer_email: str = ""
    phone: str = ""
    appointment_dt: datetime
    duration: int = 30
    title: str = ""
    location: str = ""
    staff: str = ""
    timezone: str = "UTC"
    notes: str = ""
    source_format: str  # "ics" or "csv"
    is_duplicate: bool = False
    existing_id: int | None = None


class ImportConfirmItem(BaseModel):
    """A single event in the confirm request, with user's action choice."""
    customer_name: str = Field(..., min_length=1, max_length=255)
    customer_email: str = Field(default="", max_length=255)
    phone: str = Field(default="", max_length=20)
    appointment_dt: datetime
    duration: int = 30
    title: str = ""
    location: str = ""
    staff: str = ""
    timezone: str = Field(default="UTC", max_length=50)
    notes: str = ""
    action: str = "create"  # "create" | "rename" | "replace" | "skip"
    existing_id: int | None = None


class ImportConfirmRequest(BaseModel):
    """Batch import confirmation payload."""
    events: list[ImportConfirmItem]
    default_phone: str = ""


class ImportConfirmResponse(BaseModel):
    """Result of a confirmed batch import."""
    imported: int
    replaced: int
    skipped: int
    errors: list[str]
