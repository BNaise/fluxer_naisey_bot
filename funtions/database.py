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
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS prefixes (
            server_id TEXT PRIMARY KEY,
            prefix TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS last_hugged (
            server_id TEXT NOT NULL,
            target_id TEXT NOT NULL,
            hugger_id TEXT NOT NULL,
            hugged_at TIMESTAMP NOT NULL DEFAULT NOW(),
            PRIMARY KEY (server_id, target_id)
        )
    """)

    conn.commit()
    cursor.close()
    conn.close()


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


def get_bot_prefix(bot, message):
    if message.guild is None:
        return DEFAULT_PREFIX

    return get_prefix(message.guild.id)

HUG_EXPIRY_DAYS = 1

def get_last_hugger(server_id, target_id):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """SELECT hugger_id FROM last_hugged WHERE server_id = %s AND target_id = %s AND hugged_at > NOW() - make_interval(days => %s)""",
        (str(server_id), str(target_id), HUG_EXPIRY_DAYS)
    )

    result = cursor.fetchone()

    cursor.close()
    conn.close()

    return result[0] if result else None

def set_last_hugger(server_id, target_id, hugger_id):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO last_hugged (server_id, target_id, hugger_id, hugged_at)
        VALUES (%s, %s, %s, NOW())
        ON CONFLICT (server_id, target_id)
        DO UPDATE SET hugger_id = EXCLUDED.hugger_id, hugged_at = NOW()
    """, (str(server_id), str(target_id), str(hugger_id)))

    cursor.execute("""
        DELETE FROM last_hugged
        WHERE hugged_at < NOW() - make_interval(days => %s)
    """, (HUG_EXPIRY_DAYS,))

    conn.commit()
    cursor.close()
    conn.close()


def clear_last_hugger(server_id, target_id):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        "DELETE FROM last_hugged WHERE server_id = %s AND target_id = %s",
        (str(server_id), str(target_id))
    )

    conn.commit()
    cursor.close()
    conn.close()

def init_db_start():
    init_db()
