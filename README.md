# WhatsApp Appointment Reminder System

A full-stack appointment management system with automated WhatsApp reminders.

## Tech Stack

- **Backend**: FastAPI + Uvicorn (Python)
- **Database**: PostgreSQL with psycopg2-binary
- **Scheduler**: APScheduler (1-minute interval cron)
- **Frontend**: HTML5 / CSS3 / Vanilla JavaScript

## Quick Start

### 1. Prerequisites

- Python 3.11+
- PostgreSQL installed and running

### 2. Create the Database

```bash
psql -U postgres -c "CREATE DATABASE appointments_db;"
```

### 3. Configure Environment

Edit `.env` with your PostgreSQL credentials:

```env
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/appointments_db
```

### 4. Set Up Python Environment

```bash
python -m venv venv
.\venv\Scripts\activate      # Windows
# source venv/bin/activate   # Linux/macOS

pip install -r backend/requirements.txt
```

### 5. Run the Server

```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Open **http://localhost:8000** in your browser.

## API Endpoints

| Method   | Path                        | Description                        |
|----------|-----------------------------|------------------------------------|
| `GET`    | `/api/appointments`         | List all appointments              |
| `POST`   | `/api/appointments`         | Create appointment + send confirm  |
| `DELETE` | `/api/appointments/{id}`    | Delete an appointment              |

## How Reminders Work

- APScheduler runs a cron job **every 60 seconds**
- It queries appointments between **58-62 minutes** from now (+-2 min window)
- If a match is found and `sent_reminder = FALSE`, a simulated WhatsApp message is logged to the terminal and the flag is flipped to `TRUE`

## Project Structure

```
Whatsapp Reminder/
├── backend/
│   ├── main.py           # FastAPI app, routes, scheduler
│   ├── db.py             # PostgreSQL connection pool
│   ├── models.py         # Pydantic schemas
│   ├── whatsapp.py       # Message templates (simulated)
│   └── requirements.txt  # Python dependencies
├── frontend/
│   └── index.html        # Dashboard UI
├── .env                  # Environment variables
├── .gitignore
└── README.md
```
