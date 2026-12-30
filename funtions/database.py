import asyncio
import psycopg2
import os
import time
from contextlib import closing

DEFAULT_PREFIX = "!"

def get_connection():
    return psycopg2.connect(
        os.getenv("DATABASE_URL"),
        connect_timeout=30
    )


def init_db():
    with closing(get_connection()) as conn, conn, conn.cursor() as cursor:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS prefixes (
                server_id TEXT PRIMARY KEY,
                prefix TEXT NOT NULL
            )
        """)
        # Upgrade existing installations atomically, keeping pending hugs and timestamps.
        cursor.execute("""
            DO $$
            BEGIN
                IF to_regclass('last_hugged') IS NOT NULL
                   AND to_regclass('pending_affection') IS NULL THEN
                    ALTER TABLE last_hugged RENAME TO pending_affection;
                    ALTER TABLE pending_affection RENAME COLUMN server_id TO scope;
                    ALTER TABLE pending_affection RENAME COLUMN hugger_id TO sender_id;
                    ALTER TABLE pending_affection RENAME COLUMN hugged_at TO sent_at;
                    ALTER TABLE pending_affection ADD COLUMN command TEXT NOT NULL DEFAULT 'hug';
                    ALTER TABLE pending_affection ALTER COLUMN command DROP DEFAULT;
                    ALTER TABLE pending_affection DROP CONSTRAINT last_hugged_pkey,
                        ADD PRIMARY KEY (scope, command, sender_id, target_id);
                END IF;
            END $$;
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS pending_affection (
                scope TEXT NOT NULL,
                command TEXT NOT NULL,
                sender_id TEXT NOT NULL,
                target_id TEXT NOT NULL,
                sent_at TIMESTAMP NOT NULL DEFAULT NOW(),
                PRIMARY KEY (scope, command, sender_id, target_id)
            )
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS pending_affection_expiry ON pending_affection (sent_at)
        """)


# Prefix cache: avoids a database round-trip on every incoming message
_prefix_cache = {}
_db_down_until = 0.0
DB_RETRY_SECONDS = 30


def read_prefix(server_id):
    """Read the saved value. A panel must distinguish an outage from a default."""
    with closing(get_connection()) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT prefix FROM prefixes WHERE server_id = %s", (str(server_id),))
        result = cursor.fetchone()
    return result[0] if result else DEFAULT_PREFIX


def get_prefix(server_id):
    global _db_down_until

    key = str(server_id)
    if key in _prefix_cache:
        return _prefix_cache[key]

    # Database failed recently: skip it and use the default for a while
    if time.monotonic() < _db_down_until:
        return DEFAULT_PREFIX

    try:
        prefix = read_prefix(key)
    except psycopg2.Error:
        _db_down_until = time.monotonic() + DB_RETRY_SECONDS
        return DEFAULT_PREFIX

    _prefix_cache[key] = prefix
    return prefix


def set_prefix(server_id, prefix):
    with closing(get_connection()) as conn, conn, conn.cursor() as cursor:
        cursor.execute("""
            INSERT INTO prefixes (server_id, prefix)
            VALUES (%s, %s)
            ON CONFLICT (server_id)
            DO UPDATE SET prefix = EXCLUDED.prefix
        """, (str(server_id), prefix))

    _prefix_cache[str(server_id)] = prefix


async def get_bot_prefix(bot, message):
    if message.guild is None:
        return DEFAULT_PREFIX

    # Cached prefixes need no thread; only a real database read does
    key = str(message.guild.id)
    if key in _prefix_cache:
        return _prefix_cache[key]

    return await asyncio.to_thread(get_prefix, key)


def record_affection(scope, command, sender_id, target_ids):
    """Consume matching returns and remember the other targets in one transaction."""
    scope, sender = str(scope), str(sender_id)
    targets = {str(uid) for uid in target_ids} - {sender}
    if not targets:
        return set()

    with closing(get_connection()) as conn, conn, conn.cursor() as cursor:
        # Serialize simultaneous returns within this command and conversation.
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s), hashtext(%s))", (scope, command))
        cursor.execute("DELETE FROM pending_affection WHERE sent_at < NOW() - INTERVAL '1 day'")
        cursor.execute("""
            DELETE FROM pending_affection
            WHERE scope = %s AND command = %s AND target_id = %s AND sender_id = ANY(%s)
            RETURNING sender_id
        """, (scope, command, sender, list(targets)))
        returned = {row[0] for row in cursor.fetchall()}
        remaining = targets - returned
        if remaining:
            cursor.execute("""
                INSERT INTO pending_affection (scope, command, sender_id, target_id)
                SELECT %s, %s, %s, unnest(%s::text[])
                ON CONFLICT (scope, command, sender_id, target_id)
                DO UPDATE SET sent_at = NOW()
            """, (scope, command, sender, list(remaining)))
        return returned
