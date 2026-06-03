"""
FastAPI application — API routes, APScheduler cron, and static file serving.
"""

import os
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, BackgroundTasks, UploadFile, File, Form, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv
import jwt
from pydantic import BaseModel
import bcrypt

from backend.db import init_db, get_connection, put_connection, close_pool
from backend.email_service import send_login_notification
from backend.models import (
    AppointmentIn, AppointmentOut, AppointmentResponse,
    UserRegister, UserLogin,
    ImportPreviewItem, ImportConfirmItem, ImportConfirmRequest, ImportConfirmResponse,
)
from backend.whatsapp import send_confirmation, send_reminder, send_bulk_confirmation, BULK_THRESHOLD
from backend.importer import parse_ics, parse_csv, check_duplicates

load_dotenv()

SECRET_KEY = os.getenv("JWT_SECRET")
ALGORITHM = "HS256"
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

if not SECRET_KEY:
    raise ValueError("JWT_SECRET environment variable is missing. Please set it in your .env file.")

if not ADMIN_PASSWORD:
    raise ValueError("ADMIN_PASSWORD environment variable is missing. Please set it in your .env file.")

security = HTTPBearer()

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
            
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM users WHERE id = %s", (int(user_id),))
                if not cur.fetchone():
                    raise HTTPException(status_code=401, detail="User no longer exists")
        finally:
            put_connection(conn)
            
        return int(user_id)
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid token")


# ── APScheduler ────────────────────────────────────────────────────────
scheduler = BackgroundScheduler()


def check_and_send_reminders():
    """
    Cron job: runs every minute.
    Finds appointments between 58 and 62 minutes from now (±2 min window)
    that haven't had a reminder sent yet, dispatches reminders, and flips the flag.
    """
    now = datetime.now(timezone.utc)
    window_start = now + timedelta(minutes=58)
    window_end = now + timedelta(minutes=62)

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, customer_name, customer_email, phone, appointment_dt, timezone, title
                FROM appointments
                WHERE appointment_dt BETWEEN %s AND %s
                  AND sent_reminder = FALSE
                """,
                (window_start, window_end),
            )
            rows = cur.fetchall()

            for row in rows:
                appt_id, name, email, phone, dt, tz, title = row
                if email: # Only send if email exists
                    send_reminder(name, email, dt, tz, title, phone)
                cur.execute(
                    "UPDATE appointments SET sent_reminder = TRUE WHERE id = %s",
                    (appt_id,),
                )

        conn.commit()

        if rows:
            print(f"\033[96m[CRON] Reminder cron: dispatched {len(rows)} reminder(s).\033[0m")
    except Exception as e:
        conn.rollback()
        print(f"\033[91m[FAIL] Reminder cron error: {e}\033[0m")
    finally:
        put_connection(conn)


# ── Application Lifespan ───────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown logic."""
    # Startup
    init_db()
    scheduler.add_job(check_and_send_reminders, "interval", minutes=1, id="reminder_cron")
    scheduler.start()
    print("\033[92m[OK] Scheduler started - checking reminders every 60 seconds.\033[0m")
    yield
    # Shutdown
    scheduler.shutdown(wait=False)
    close_pool()


# ── FastAPI App ────────────────────────────────────────────────────────
app = FastAPI(
    title="WhatsApp Appointment Reminder",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── API Routes ─────────────────────────────────────────────────────────

@app.post("/api/auth/register")
def register(user: UserRegister):
    hashed_password = bcrypt.hashpw(user.password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (username, full_name, email, phone, password_hash)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (user.username, user.full_name, user.email, user.phone, hashed_password)
            )
            user_id = cur.fetchone()[0]
        conn.commit()
        return {"message": "User registered successfully"}
    except Exception as e:
        conn.rollback()
        error_msg = str(e).lower()
        if "unique" in error_msg:
            raise HTTPException(status_code=400, detail="Account already exists (username, email or phone is already registered).")
        raise HTTPException(status_code=500, detail="Database error during registration.")
    finally:
        put_connection(conn)

@app.post("/api/auth/login")
def login(req: UserLogin, request: Request, background_tasks: BackgroundTasks):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, email, password_hash FROM users WHERE email = %s OR phone = %s",
                (req.identifier, req.identifier)
            )
            row = cur.fetchone()
            
        if not row:
            raise HTTPException(status_code=401, detail="Account not found.")
            
        user_id, username, email, hashed_pw = row
        if not bcrypt.checkpw(req.password.encode('utf-8'), hashed_pw.encode('utf-8')):
            raise HTTPException(status_code=401, detail="Incorrect password.")
            
        # Dispatch email notification in background
        client_ip = request.client.host if request.client else "Unknown"
        if email:
            background_tasks.add_task(send_login_notification, email, username, client_ip)
            
        token = jwt.encode(
            {"sub": str(user_id), "exp": datetime.now(timezone.utc) + timedelta(days=7)}, 
            SECRET_KEY, 
            algorithm=ALGORITHM
        )
        return {"access_token": token, "token_type": "bearer"}
    finally:
        put_connection(conn)


@app.get("/api/appointments", response_model=list[AppointmentOut])
def list_appointments(user_id: int = Depends(get_current_user)):
    """Return all appointments ordered by date ascending."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT id, customer_name, customer_email, phone, appointment_dt, duration, title, location, staff, timezone, notes, sent_reminder, created_at
                FROM appointments
                WHERE user_id = %s
                ORDER BY appointment_dt ASC
            """, (user_id,))
            rows = cur.fetchall()
            
        appointments = []
        for r in rows:
            appointments.append(AppointmentOut(
                id=r[0],
                customer_name=r[1],
                customer_email=r[2],
                phone=r[3] or "",
                appointment_dt=r[4],
                duration=r[5],
                title=r[6] or "",
                location=r[7] or "",
                staff=r[8] or "",
                timezone=r[9] or "UTC",
                notes=r[10] or "",
                sent_reminder=r[11],
                created_at=r[12]
            ))
        return appointments
    finally:
        put_connection(conn)


@app.post("/api/appointments", response_model=AppointmentResponse, status_code=201)
def create_appointment(data: AppointmentIn, user_id: int = Depends(get_current_user)):
    """Create a new appointment and dispatch a WhatsApp confirmation."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO appointments 
                (user_id, customer_name, customer_email, phone, appointment_dt, duration, title, location, staff, timezone, notes)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (user_id, data.customer_name, data.customer_email, data.phone, data.appointment_dt, data.duration, data.title, data.location, data.staff, data.timezone, data.notes),
            )
            appt_id = cur.fetchone()[0]
        conn.commit()

        # Dispatch confirmation message if email is provided
        status = "skipped"
        if data.customer_email.strip():
            status = send_confirmation(data.customer_name, data.customer_email, data.appointment_dt, data.timezone, data.title, data.phone)

        return AppointmentResponse(
            id=appt_id,
            message=f"Appointment for {data.customer_name} created successfully.",
            whatsapp_status=status,
        )
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        put_connection(conn)


@app.delete("/api/appointments/{appt_id}")
def delete_appointment(appt_id: int, user_id: int = Depends(get_current_user)):
    """Delete an appointment by ID."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM appointments WHERE id = %s AND user_id = %s RETURNING id", (appt_id, user_id))
            deleted = cur.fetchone()
            if not deleted:
                raise HTTPException(status_code=404, detail="Appointment not found")
        conn.commit()
        return {"message": f"Appointment {appt_id} deleted."}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        put_connection(conn)


# ── Import Endpoints ───────────────────────────────────────────────────

@app.post("/api/import/parse")
async def import_parse(
    file: UploadFile = File(...),
    timezone: str = Form(default="UTC"),
    user_id: int = Depends(get_current_user)
):
    """
    Upload an .ics or .csv file, parse it, and return a preview
    with duplicate detection against existing appointments.
    """
    # Validate file extension
    filename = file.filename or ""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ("ics", "csv"):
        raise HTTPException(status_code=400, detail=f"Unsupported file type '.{ext}'. Upload .ics or .csv files.")

    # Read file bytes
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    # Parse
    if ext == "ics":
        result = parse_ics(content, fallback_tz=timezone)
    else:
        result = parse_csv(content, fallback_tz=timezone)

    # Fetch existing appointments for duplicate detection
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, customer_name, appointment_dt FROM appointments WHERE user_id = %s", (user_id,))
            existing = [
                {"id": r[0], "customer_name": r[1], "appointment_dt": r[2]}
                for r in cur.fetchall()
            ]
    finally:
        put_connection(conn)

    # Check duplicates
    if existing:
        result.events = check_duplicates(result.events, existing)

    return {
        "events": result.events,
        "errors": result.errors,
        "column_mapping": result.column_mapping,
        "total_raw": result.total_raw,
    }


@app.post("/api/import/confirm", response_model=ImportConfirmResponse)
def import_confirm(data: ImportConfirmRequest, user_id: int = Depends(get_current_user)):
    """
    Confirm and bulk-insert reviewed events from the import preview.
    Handles per-event actions: create, rename, replace, skip.
    Applies WhatsApp bulk threshold logic.
    """
    imported = 0
    replaced = 0
    skipped = 0
    errors = []
    imported_events = []  # Track for bulk WhatsApp

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for i, evt in enumerate(data.events):
                try:
                    phone = evt.phone.strip() or data.default_phone.strip()
                    
                    if evt.action == "skip":
                        skipped += 1
                        continue

                    elif evt.action == "replace" and evt.existing_id is not None:
                        cur.execute("""
                            UPDATE appointments
                            SET customer_name = %s, customer_email = %s, phone = %s, appointment_dt = %s, 
                                duration = %s, title = %s, location = %s, staff = %s, timezone = %s, notes = %s, sent_reminder = FALSE
                            WHERE id = %s AND user_id = %s
                        """, (
                            evt.customer_name, evt.customer_email, phone, evt.appointment_dt,
                            evt.duration, evt.title, evt.location, evt.staff, evt.timezone, evt.notes, evt.existing_id, user_id),
                        )
                        replaced += 1
                        imported_events.append({
                            "customer_name": evt.customer_name,
                            "title": evt.title,
                            "appointment_dt": evt.appointment_dt.isoformat(),
                        })

                    elif evt.action == "rename":
                        name = evt.customer_name + " (2)"
                        cur.execute(
                            """
                            INSERT INTO appointments (user_id, customer_name, customer_email, phone, appointment_dt, duration, title, location, staff, timezone, notes)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (user_id, name, evt.customer_email, phone, evt.appointment_dt, evt.duration, evt.title, evt.location, evt.staff, evt.timezone, evt.notes),
                        )
                        imported += 1
                        imported_events.append({
                            "customer_name": name,
                            "title": evt.title,
                            "appointment_dt": evt.appointment_dt.isoformat(),
                        })

                    else:  # "create"
                        cur.execute(
                            """
                            INSERT INTO appointments (user_id, customer_name, customer_email, phone, appointment_dt, duration, title, location, staff, timezone, notes)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (user_id, evt.customer_name, evt.customer_email, phone, evt.appointment_dt, evt.duration, evt.title, evt.location, evt.staff, evt.timezone, evt.notes),
                        )
                        imported += 1
                        imported_events.append({
                            "customer_name": evt.customer_name,
                            "title": evt.title,
                            "appointment_dt": evt.appointment_dt.isoformat(),
                        })

                except Exception as e:
                    errors.append(f"Event '{evt.patient_name}': {e}")
                    skipped += 1

        conn.commit()
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        put_connection(conn)

    # Email notifications
    total_actioned = imported + replaced
    if total_actioned > 0:
        # Determine the email to send to (use default or first event's email)
        notif_email = ""
        # Not handling default_email as there's no default_email yet, just use the first event's email
        if data.events:
            notif_email = data.events[0].customer_email.strip()

        if notif_email:
            notif_tz = data.events[0].timezone if data.events else "UTC"
            notif_phone = data.events[0].phone.strip() if data.events else ""

            if total_actioned >= BULK_THRESHOLD:
                send_bulk_confirmation(notif_email, imported_events, notif_tz)
            else:
                for evt_data in imported_events:
                    from dateutil.parser import parse as dt_parse
                    evt_dt = dt_parse(evt_data["appointment_dt"])
                    send_confirmation(evt_data["customer_name"], notif_email, evt_dt, notif_tz, evt_data.get("title", ""), notif_phone)

    return ImportConfirmResponse(
        imported=imported,
        replaced=replaced,
        skipped=skipped,
        errors=errors,
    )


# ── Serve Frontend ─────────────────────────────────────────────────────
# Determine the base directory (project root)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")


@app.get("/")
def serve_index():
    """Serve the main dashboard page."""
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))

@app.get("/login")
def serve_login():
    """Serve the login page."""
    return FileResponse(os.path.join(FRONTEND_DIR, "login.html"))

@app.get("/register")
def serve_register():
    """Serve the register page."""
    return FileResponse(os.path.join(FRONTEND_DIR, "register.html"))


# Mount static assets (CSS, JS, images) under /static if needed
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
