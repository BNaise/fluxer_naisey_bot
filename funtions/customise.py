"""Apply Naisey's global MOTD and presence to its Fluxer session."""
import asyncio
import logging

from fluxer.gateway import GatewayPayload
from fluxer.enums import GatewayOpcode

from funtions import motd

log = logging.getLogger(__name__)
STATES = ("online", "idle", "dnd")
MAX_STATUS_LENGTH = 128


class CustomStatus:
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
            self.saved = await asyncio.to_thread(motd.load_global, str(self.bot.user.id))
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
                    (not isinstance(message, str) or len(message) > MAX_STATUS_LENGTH or "\0" in message)):
                raise ValueError(f"Use online, idle or dnd and at most {MAX_STATUS_LENGTH} characters.")
            message = (message or "").strip() or None
            await asyncio.to_thread(motd.save_global, str(self.bot.user.id), message, presence)
            self.saved = (message, presence)
            try:
                await self.publish()
            except Exception:
                return "Status saved. Could not publish to Fluxer. It will retry on the next Ready event."
        return None


def install_custom_status(bot):
    if not hasattr(bot, "naisey_status"):
        state = bot.naisey_status = CustomStatus(bot)

        @bot.event
        async def on_ready():
            await state.restore()
    return bot.naisey_status
