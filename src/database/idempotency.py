
import hashlib
import uuid
import json
import os
import sqlite3

from pathlib import Path
from contextlib import contextmanager


# Database configuration.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATABASE_PATH = Path(
    os.getenv(
        "SENTINEL_DB_PATH",
        str(PROJECT_ROOT / "data" / "sentinel.db"),
    )
)

RESERVATION_LEASE_SECONDS = 60
HEARTBEAT_INTERVAL_SECONDS = 15

DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_connection():
    """Open and safely manage a SQLite database connection."""
    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=30,
    )

    try:
        connection.row_factory = sqlite3.Row
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def initialize_storage():
    """Create or upgrade the audit database."""
    with get_connection() as connection:

        connection.execute("PRAGMA journal_mode=WAL")

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_records (
                call_id TEXT PRIMARY KEY,
                fingerprint TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK (status IN ('in_progress', 'completed')),
                result_json TEXT,
                reservation_token TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        columns = connection.execute(
            "PRAGMA table_info(audit_records)"
        ).fetchall()

        column_names = {
            column["name"] for column in columns
        }

        if "reservation_token" not in column_names:
            connection.execute(
                """
                ALTER TABLE audit_records
                ADD COLUMN reservation_token TEXT
                """
            )


# Initialize storage when this module is imported.
initialize_storage()


def generate_request_fingerprint(request_data: dict) -> str:
    """Generate a stable SHA-256 fingerprint for a request."""
    serialized_data = json.dumps(
        request_data,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )

    return hashlib.sha256(
        serialized_data.encode("utf-8")
    ).hexdigest()


def reserve_audit(call_id: str, fingerprint: str) -> dict:
    """Atomically reserve a call ID before starting its audit."""
    with get_connection() as connection:

        connection.execute("BEGIN IMMEDIATE")

        existing = connection.execute(
            """
            SELECT
                fingerprint,
                status,
                result_json,
                updated_at
            FROM audit_records
            WHERE call_id = ?
            """,
            (call_id,),
        ).fetchone()

        reservation_token = str(uuid.uuid4())

        if existing is None:
            connection.execute(
                """
                INSERT INTO audit_records (
                    call_id,
                    fingerprint,
                    status,
                    reservation_token
                )
                VALUES (?, ?, 'in_progress', ?)
                """,
                (call_id, fingerprint, reservation_token),
            )

            return {
                "status": "reserved",
                "reservation_token": reservation_token,
            }

        if existing["fingerprint"] != fingerprint:
            return {"status": "conflict"}

        if existing["status"] == "completed":
            return {
                "status": "completed",
                "result": json.loads(existing["result_json"]),
            }

        expired = connection.execute(
            """
            SELECT
                julianday('now') - julianday(?) >
                (? / 86400.0) AS is_expired
            """,
            (
                existing["updated_at"],
                RESERVATION_LEASE_SECONDS,
            ),
        ).fetchone()["is_expired"]

        if not expired:
            return {"status": "in_progress"}

        cursor = connection.execute(
            """
            UPDATE audit_records
            SET
                reservation_token = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE
                call_id = ?
                AND fingerprint = ?
                AND status = 'in_progress'
            """,
            (
                reservation_token,
                call_id,
                fingerprint,
            ),
        )

        if cursor.rowcount != 1:
            return {"status": "in_progress"}

        return {
            "status": "reserved",
            "reservation_token": reservation_token,
        }


def refresh_audit_heartbeat(
    call_id: str,
    fingerprint: str,
    reservation_token: str,
) -> bool:
    """Refresh a reservation only when the worker still owns it."""
    with get_connection() as connection:

        cursor = connection.execute(
            """
            UPDATE audit_records
            SET updated_at = CURRENT_TIMESTAMP
            WHERE
                call_id = ?
                AND fingerprint = ?
                AND reservation_token = ?
                AND status = 'in_progress'
            """,
            (call_id, fingerprint, reservation_token),
        )

        return cursor.rowcount == 1


def save_audit_result(
    call_id: str,
    fingerprint: str,
    reservation_token: str,
    result: dict,
):
    """Save the result only when this worker owns the reservation."""
    serialized_result = json.dumps(result)

    with get_connection() as connection:

        cursor = connection.execute(
            """
            UPDATE audit_records
            SET
                status = 'completed',
                result_json = ?,
                reservation_token = NULL,
                updated_at = CURRENT_TIMESTAMP
            WHERE
                call_id = ?
                AND fingerprint = ?
                AND reservation_token = ?
                AND status = 'in_progress'
            """,
            (
                serialized_result,
                call_id,
                fingerprint,
                reservation_token,
            ),
        )

        if cursor.rowcount != 1:
            raise RuntimeError(
                "Audit result could not be persisted: "
                "reservation missing, mismatched, expired, "
                "or owned by another worker."
            )


def release_audit(
    call_id: str,
    fingerprint: str,
    reservation_token: str,
):
    """Release a reservation only when this worker owns it."""
    with get_connection() as connection:

        connection.execute(
            """
            DELETE FROM audit_records
            WHERE
                call_id = ?
                AND fingerprint = ?
                AND reservation_token = ?
                AND status = 'in_progress'
            """,
            (call_id, fingerprint, reservation_token),
        )


def get_audit_record(call_id: str) -> dict | None:
    """Retrieve an audit's current status and saved result."""
    with get_connection() as connection:

        record = connection.execute(
            """
            SELECT
                call_id,
                status,
                result_json,
                created_at,
                updated_at
            FROM audit_records
            WHERE call_id = ?
            """,
            (call_id,),
        ).fetchone()

        if record is None:
            return None

        return {
            "call_id": record["call_id"],
            "status": record["status"],
            "result": (
                json.loads(record["result_json"])
                if record["result_json"]
                else None
            ),
            "created_at": record["created_at"],
            "updated_at": record["updated_at"],
        }


def clear_audit_storage():
    """Clear audit records between automated tests."""
    with get_connection() as connection:
        connection.execute("DELETE FROM audit_records")
