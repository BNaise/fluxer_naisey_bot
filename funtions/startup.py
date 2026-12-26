"""Start the core bot without importing optional integrations."""
import asyncio
import logging
import os


log = logging.getLogger(__name__)


def panel_enabled():
    return os.getenv("PANEL_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}


def install_startup(bot):
    from funtions.customise import install_custom_status

    install_custom_status(bot)
    agent = None

    @bot.event
    async def on_ready():
        nonlocal agent
        print(f"Bot is online! Logged in as {bot.user.username}")
        if not panel_enabled() or not all(os.getenv(k) for k in ("PANEL_URL", "AGENT_TOKEN")):
            return
        if agent is not None and not agent.done():
            return
        agent = asyncio.create_task(run_agent(bot))


async def run_agent(bot):
    try:
        from funtions.panel.panel import connect_panel
        await connect_panel(bot)
    except Exception as exc:
        log.warning("Panel unavailable (%s). Bot will continue standalone.", type(exc).__name__)
