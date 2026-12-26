"""Store each bot's global MOTD and presence together in PostgreSQL."""
from contextlib import closing

from funtions import database


def load_global(bot_id):
    """Return (message, presence), or None if no global MOTD has been saved."""
    with closing(database.get_connection()) as db, db, db.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS naisey_motd (
                bot_id TEXT NOT NULL,
                scope TEXT NOT NULL,
                message TEXT,
                presence TEXT NOT NULL DEFAULT 'online',
                PRIMARY KEY (bot_id, scope)
            )
        """)
        cur.execute("""
            SELECT message, presence FROM naisey_motd
            WHERE bot_id=%s AND scope='global'
        """, (bot_id,))
        return cur.fetchone()


def save_global(bot_id, message, presence):
    """Update the global row, retaining presence when the message is cleared."""
    with closing(database.get_connection()) as db, db, db.cursor() as cur:
        cur.execute("""
            INSERT INTO naisey_motd (bot_id, scope, message, presence)
            VALUES (%s, 'global', %s, %s)
            ON CONFLICT (bot_id, scope) DO UPDATE
            SET message=EXCLUDED.message, presence=EXCLUDED.presence
        """, (bot_id, message, presence))
