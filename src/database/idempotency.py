# Import hashlib to generate unique fingerprints for audit requests.
import hashlib

# Generate unique ownership tokens for audit reservations.
import uuid

# Import json to serialize request data and store audit results.
import json

# Import os to read the optional database path from environment variables.
import os

# Import sqlite3 to provide persistent, transactional storage.
import sqlite3

# Import Path to construct database paths safely.
from pathlib import Path
from contextlib import contextmanager


# Find the project's root directory.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Allow the database location to be configured through an environment variable.
# Otherwise, store the database inside the project's data directory.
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


# Create the database directory if it does not already exist.
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_connection():
    # Open a SQLite connection with a timeout for concurrent access.
    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=30,
    )

    try:
        # Enable dictionary-like access to database rows.
        connection.row_factory = sqlite3.Row

        # Enable write-ahead logging for improved concurrency.
        connection.execute("PRAGMA journal_mode=WAL")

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
        # Always close the database connection.
        connection.close()


# Create or upgrade the database table.
def initialize_storage():
    # Open a database connection.
    with get_connection() as connection:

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

        # Collect the names of existing columns.
        column_names = {
            column["name"] for column in columns
        }

        # Upgrade older databases without deleting existing records.
        if "reservation_token" not in column_names:

            # Add the ownership-token column to the existing table.
            connection.execute(
                """
                ALTER TABLE audit_records
                ADD COLUMN reservation_token TEXT
                """
            )


# Initialize the database when this module is imported.
initialize_storage()


# Generate a stable fingerprint for the complete request.
def generate_request_fingerprint(request_data: dict) -> str:
    # Serialize the request with sorted keys for consistent hashing.
    serialized_data = json.dumps(
        request_data,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )

    # Return a SHA-256 fingerprint of the serialized request.
    return hashlib.sha256(
        serialized_data.encode("utf-8")
    ).hexdigest()


# Atomically reserve a call ID before starting its audit.
def reserve_audit(call_id: str, fingerprint: str) -> dict:
    # Open a database connection.
    with get_connection() as connection:

        # Acquire a write transaction to prevent simultaneous reservations.
        connection.execute("BEGIN IMMEDIATE")

        # Retrieve the existing audit record, if one exists.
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

        # Generate a unique ownership token for this reservation attempt.
        reservation_token = str(uuid.uuid4())

        # Create a new reservation if this call ID has never been used.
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

        # Return the cached result if the audit is already completed.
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

        # Keep the existing reservation if its lease is still active.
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

        # Ensure that the expired reservation was successfully reclaimed.
        if cursor.rowcount != 1:
            return {"status": "in_progress"}

        # Return the new ownership token to the worker.
        return {
            "status": "reserved",
            "reservation_token": reservation_token,
        }

# Refresh a reservation only when the worker still owns it.
def refresh_audit_heartbeat(
    call_id: str,
    fingerprint: str,
    reservation_token: str,
) -> bool:

    # Open a database connection.
    with get_connection() as connection:

        # Refresh only the reservation matching all ownership details.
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

        # Return True only if the current worker owns the reservation.
        return cursor.rowcount == 1

# Save the audit result only when the worker still owns the reservation.
def save_audit_result(
    call_id: str,
    fingerprint: str,
    reservation_token: str,
    result: dict,
):
    # Convert the result dictionary into JSON.
    serialized_result = json.dumps(result)

    # Open a database connection.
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

# Release a reservation only when the worker still owns it.
def release_audit(
    call_id: str,
    fingerprint: str,
    reservation_token: str,
):
    # Open a database connection.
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
# Clear storage between automated tests.
def clear_audit_storage():
    # Open a database connection.
    with get_connection() as connection:

        # Delete all audit records without deleting the database itself.
        connection.execute("DELETE FROM audit_records")
