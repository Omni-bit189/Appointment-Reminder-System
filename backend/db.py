"""
PostgreSQL connection pooling and database initialization.

Uses psycopg2 with a SimpleConnectionPool for synchronous access.
The pool is initialized at module import time from DATABASE_URL in .env.
"""

import os
import psycopg2
from psycopg2 import pool
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/appointments_db")

# ── Connection Pool ────────────────────────────────────────────────────
_pool: pool.SimpleConnectionPool | None = None


def _get_pool() -> pool.SimpleConnectionPool:
    """Lazily initialize and return the connection pool."""
    global _pool
    if _pool is None or _pool.closed:
        _pool = pool.SimpleConnectionPool(minconn=2, maxconn=10, dsn=DATABASE_URL)
    return _pool


def get_connection():
    """Acquire a connection from the pool."""
    return _get_pool().getconn()


def put_connection(conn):
    """Return a connection to the pool."""
    _get_pool().putconn(conn)


def init_db():
    """
    Create the appointments table if it doesn't exist.
    Called once on application startup.
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id              SERIAL PRIMARY KEY,
                    username        VARCHAR(255)    UNIQUE NOT NULL,
                    full_name       VARCHAR(255)    NOT NULL,
                    email           VARCHAR(255)    UNIQUE,
                    phone           VARCHAR(20)     UNIQUE,
                    password_hash   VARCHAR(255)    NOT NULL,
                    created_at      TIMESTAMPTZ     DEFAULT NOW()
                );
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS appointments (
                    id              SERIAL PRIMARY KEY,
                    user_id         INT             REFERENCES users(id) ON DELETE CASCADE,
                    customer_name   VARCHAR(255)    NOT NULL,
                    customer_email  VARCHAR(255)    DEFAULT '',
                    phone           VARCHAR(20)     DEFAULT '',
                    appointment_dt  TIMESTAMPTZ     NOT NULL,
                    duration        INT             DEFAULT 30,
                    title           VARCHAR(255)    DEFAULT '',
                    location        VARCHAR(255)    DEFAULT '',
                    staff           VARCHAR(255)    DEFAULT '',
                    timezone        VARCHAR(50)     NOT NULL DEFAULT 'UTC',
                    notes           TEXT            DEFAULT '',
                    sent_reminder   BOOLEAN         DEFAULT FALSE,
                    created_at      TIMESTAMPTZ     DEFAULT NOW()
                );
            """)
            
            # Index to accelerate the reminder cron query
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_appointments_reminder
                ON appointments (appointment_dt)
                WHERE sent_reminder = FALSE;
            """)
        conn.commit()
        print("\033[92m[OK] Database initialized - 'appointments' table ready.\033[0m")
    except Exception as e:
        conn.rollback()
        print(f"\033[91m[FAIL] Database initialization failed: {e}\033[0m")
        raise
    finally:
        put_connection(conn)


def close_pool():
    """Close all connections in the pool. Called on application shutdown."""
    global _pool
    if _pool and not _pool.closed:
        _pool.closeall()
        print("\033[93m[!] Connection pool closed.\033[0m")
