# Import hashlib to generate unique fingerprints for audit requests.
import hashlib

# Generate unique ownership tokens for audit reservations.
import uuid

# Serialize and deserialize audit request data.
import json

# Read optional database configuration.
import os

# Provide persistent transactional storage.
import sqlite3

# Construct database paths safely.
from pathlib import Path

# Manage database connection lifecycle.
from contextlib import contextmanager


# Find the project's root directory.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Read the configured database path or use the default.
DATABASE_PATH = Path(
    os.getenv(
        "SENTINEL_DB_PATH",
        str(PROJECT_ROOT / "data" / "sentinel.db"),
    )
)

# Maximum time an audit reservation can remain inactive.
RESERVATION_LEASE_SECONDS = 60

# Interval between reservation heartbeat updates.
HEARTBEAT_INTERVAL_SECONDS = 15

# Ensure the database directory exists.
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_connection():
    """Open and safely manage a SQLite database connection."""

    # Open a connection with a timeout for concurrent access.
    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=30,
    )

    try:
        # Enable dictionary-like access to database rows.
        connection.row_factory = sqlite3.Row

        # Provide the connection to the calling function.
        yield connection

        # Commit changes after successful execution.
        connection.commit()

    except Exception:
        # Roll back unfinished changes if an error occurs.
        connection.rollback()

        # Propagate the original exception.
        raise

    finally:
        # Always close the connection.
        connection.close()


def initialize_storage():
    """Create or upgrade the audit database."""

    with get_connection() as connection:

        # Enable WAL mode once during initialization,
        # instead of executing this PRAGMA on every connection.
        connection.execute("PRAGMA journal_mode=WAL")

        # Create the audit table if it does not exist.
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

        # Read the existing table structure.
        columns = connection.execute(
            "PRAGMA table_info(audit_records)"
        ).fetchall()

        # Collect existing column names.
        column_names = {
            column["name"] for column in columns
        }

        # Upgrade older databases without deleting records.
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

    # Serialize the request with sorted keys.
    serialized_data = json.dumps(
        request_data,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )

    # Return the SHA-256 fingerprint.
    return hashlib.sha256(
        serialized_data.encode("utf-8")
    ).hexdigest()


def reserve_audit(call_id: str, fingerprint: str) -> dict:
    """Atomically reserve a call ID before starting its audit."""

    with get_connection() as connection:

        # Acquire a write transaction to prevent simultaneous reservations.
        connection.execute("BEGIN IMMEDIATE")

        # Retrieve an existing audit record.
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

        # Generate a unique ownership token.
        reservation_token = str(uuid.uuid4())

        # Create a new reservation if this call ID is unused.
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

        # Reject reuse of a call ID with different request content.
        if existing["fingerprint"] != fingerprint:
            return {"status": "conflict"}

        # Return the cached result if the audit is completed.
        if existing["status"] == "completed":
            return {
                "status": "completed",
                "result": json.loads(existing["result_json"]),
            }

        # Check whether the unfinished reservation has expired.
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

        # Keep the existing reservation if its lease is active.
        if not expired:
            return {"status": "in_progress"}

        # Reclaim an expired reservation with a new ownership token.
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

        # Ensure the expired reservation was successfully reclaimed.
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

        # Update only the reservation matching all ownership details.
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

    # Convert the result dictionary into JSON.
    serialized_result = json.dumps(result)

    with get_connection() as connection:

        # Complete only the reservation belonging to this worker.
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

        # Ensure exactly one reservation was completed.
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

        # Delete only this worker's unfinished reservation.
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


def clear_audit_storage():
    """Clear audit records between automated tests."""

    with get_connection() as connection:

        # Delete records without deleting the database itself.
        connection.execute("DELETE FROM audit_records")