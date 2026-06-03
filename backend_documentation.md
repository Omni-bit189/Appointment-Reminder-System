# Backend Documentation: WhatsApp (Email) Appointment Reminder

This document provides a comprehensive overview of the backend architecture, the technology stack, the purpose of each file, and the core workflow of the application.

## 1. Technology Stack
The backend is built with modern, high-performance Python libraries:
* **FastAPI**: The core web framework. Chosen for its high performance, ease of building REST APIs, and native support for async operations.
* **Uvicorn**: The ASGI web server that runs the FastAPI application.
* **PostgreSQL (psycopg2-binary)**: The relational database used to store users and appointments. `psycopg2` manages connection pooling.
* **Pydantic**: Used extensively for data validation. It ensures that the JSON payloads sent by the frontend match the exact data types required.
* **APScheduler**: A background task scheduler that runs a chron-job every 60 seconds to check if any appointments are exactly 1 hour away.
* **PyJWT & bcrypt**: Used for secure authentication. `bcrypt` hashes user passwords before saving to the database, and `PyJWT` generates secure JSON Web Tokens for session management.
* **smtplib (Python Standard Library)**: Used to connect to the Gmail SMTP server and dispatch emails.

---

## 2. Codebase Structure & Functions

The backend is modularized into several files located in the `backend/` directory:

### `main.py`
**The Entry Point & API Controller**
* **Application Lifespan:** Handles server startup and shutdown. It initializes the database and starts the background scheduler thread.
* **Authentication Middleware:** Contains `get_current_user`, which intercepts API requests, decodes the JWT Bearer token, and ensures the user is logged in.
* **API Routes:** Defines all the API endpoints the frontend interacts with:
  * `/api/auth/register` & `/api/auth/login`: Handles user creation and JWT token issuance.
  * `/api/appointments` (GET, POST, DELETE): Handles fetching, creating, and deleting appointments.
  * `/api/import/preview` & `/api/import/confirm`: Handles the multi-step CSV/ICS file import process.
* **Scheduler Logic:** Contains the `check_and_send_reminders` function that is executed every 60 seconds in the background.

### `models.py`
**Data Validation Schemas**
* Defines Pydantic classes (e.g., `AppointmentIn`, `AppointmentOut`, `UserRegister`).
* When the frontend sends JSON to the backend, FastAPI uses these models to automatically validate that the data is correctly structured (e.g., ensuring `duration` is an integer and `appointment_dt` is a valid ISO timestamp).

### `db.py`
**Database Management**
* Handles the connection to PostgreSQL.
* Sets up a connection pool (`psycopg2.pool.ThreadedConnectionPool`) so the application can handle multiple concurrent requests without overwhelming the database.
* Contains `init_db()`, which automatically creates the `users` and `appointments` tables if they don't already exist.

### `email_service.py`
**Email Dispatching Engine**
* Connects to Gmail's SMTP server using credentials loaded from the `.env` file (`SMTP_EMAIL`, `SMTP_APP_PASSWORD`).
* Contains HTML templates for the three types of emails the system sends:
  1. `send_login_notification`: Security alert sent on new logins.
  2. `send_appointment_confirmation`: Sent immediately when an appointment is created.
  3. `send_appointment_reminder`: Sent 1 hour prior to the appointment.

### `whatsapp.py`
**Message Routing Layer**
* Originally designed to connect to the Meta Cloud API for WhatsApp messages.
* It now serves as a formatting layer: it takes UTC timestamps, converts them to the local timezone of the specific appointment, and then routes the formatted string to the `email_service.py` functions.
* Also handles the logic for constructing a single "Bulk Confirmation" email when a user imports a CSV with many appointments.

### `importer.py`
**File Parsing**
* Contains the parsing logic for taking raw text from `.csv` and `.ics` files and converting them into normalized Python dictionaries.
* Contains `check_duplicates` to query the database and warn the user if an imported appointment overlaps with an existing one.

---

## 3. Core Workflows

### A. Server Startup Workflow
1. You run `start_server.bat`, which launches `uvicorn backend.main:app`.
2. FastAPI triggers the `lifespan` event.
3. `init_db()` is called, ensuring the PostgreSQL tables exist.
4. `APScheduler` is launched in a separate background thread, instructed to wake up every 60 seconds.

### B. Appointment Creation Workflow
1. User clicks "Schedule & Confirm" on the frontend dashboard.
2. A POST request is sent to `/api/appointments`.
3. FastAPI intercepts the request, runs the JWT token through `get_current_user()` to verify identity, and uses `AppointmentIn` to validate the JSON payload.
4. The validated data is inserted into the PostgreSQL `appointments` table.
5. The `send_confirmation()` function is called, which formats the time to the user's timezone, and instructs `email_service.py` to dispatch the HTML email via Gmail SMTP.

### C. Reminder Cron-Job Workflow (Background)
1. Every 60 seconds, the background thread wakes up and executes `check_and_send_reminders`.
2. It calculates a 4-minute time window exactly 1 hour into the future.
3. It queries the PostgreSQL database for any appointments that fall into this time window AND have `sent_reminder = FALSE`.
4. For every appointment found, it calls `send_reminder()`, which dispatches the reminder email to the customer.
5. It then updates the database row to `sent_reminder = TRUE` so the customer doesn't get spammed if the server restarts.

### D. Bulk Import Workflow
1. User uploads a `.csv` or `.ics` file.
2. **Preview Phase:** The file is sent to `/api/import/preview`. `importer.py` parses the file and checks the database for duplicates. The frontend displays a table allowing the user to choose actions (Create, Replace, Skip).
3. **Confirm Phase:** The frontend sends the final decisions to `/api/import/confirm`.
4. `main.py` iterates over the decisions, running SQL `INSERT` and `DELETE` queries as needed.
5. If 5 or more appointments were created, instead of spamming the user with 5 separate emails, the backend aggregates them into a single list and sends one "Bulk Confirmation" email.
