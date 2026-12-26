"""Persist Naisey's global custom status and restore it on Gateway Ready."""
import asyncio
import logging
from contextlib import closing

from fluxer.gateway import GatewayPayload
from fluxer.enums import GatewayOpcode

from funtions import database

log = logging.getLogger(__name__)
STATES = ("online", "idle", "dnd")


def _storage(bot_id, change=None):
    with closing(database.get_connection()) as db, db, db.cursor() as cur:
        if change is None:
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
        message, presence = change
        cur.execute("""
            INSERT INTO naisey_motd (bot_id, scope, message, presence)
            VALUES (%s, 'global', %s, %s)
            ON CONFLICT (bot_id, scope) DO UPDATE
            SET message=EXCLUDED.message, presence=EXCLUDED.presence
        """, (bot_id, message, presence))


class Motd:
    def __init__(self, bot):
        self.bot = bot
        self.available = False
        self.saved = None
        self.lock = asyncio.Lock()

    def current(self):
        return self.saved or (None, "online")

    async def publish(self):
        # fluxer.py 0.4.2 exposes only activities in update_presence.
        # Fluxer uses custom_status on the existing Gateway session.
        text, status = self.current()
        gateway = self.bot._gateway
        if not gateway or not gateway.is_connected:
            raise ConnectionError("Gateway disconnected")
        await gateway._send(GatewayPayload(op=GatewayOpcode.PRESENCE_UPDATE, d={
            "status": status, "afk": False, "custom_status": {"text": text} if text else None,
        }))

    async def load(self):
        if not self.available:
            self.saved = await asyncio.to_thread(_storage, str(self.bot.user.id))
            self.available = True

    async def restore(self):
        async with self.lock:
            try:
                await self.load()
                if self.saved is not None:
                    await self.publish()
            except Exception as exc:
                log.warning("Could not restore Naisey's status (%s).", type(exc).__name__)

    async def save(self, changes):
        async with self.lock:
            await self.load()
            old_text, old_status = self.current()
            message = changes.get("motd", old_text)
            presence = changes.get("status", old_status)
            if presence not in STATES or (message is not None and
                    (not isinstance(message, str) or len(message) > 128 or "\0" in message)):
                raise ValueError("Use online, idle or dnd and at most 128 characters.")
            message = (message or "").strip() or None
            await asyncio.to_thread(_storage, str(self.bot.user.id), (message, presence))
            self.saved = (message, presence)
            try:
                await self.publish()
            except Exception:
                return "Status saved. Could not publish to Fluxer. It will retry on the next Ready event."
        return None


def install_motd(bot):
    if not hasattr(bot, "naisey_motd"):
        state = bot.naisey_motd = Motd(bot)

        @bot.event
        async def on_ready():
            await state.restore()
    return bot.naisey_motd
