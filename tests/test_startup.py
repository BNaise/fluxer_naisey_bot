"""Regression tests for standalone and managed startup. No live services required."""
import asyncio
import os
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from funtions.startup import install_startup


class StartupTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.handlers = []
        self.bot = SimpleNamespace(
            user=SimpleNamespace(id=42, username="Naisey"),
            event=self.handlers.append,
            _gateway=SimpleNamespace(is_connected=True, _send=AsyncMock()),
        )
        install_startup(self.bot)
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("funtions.motd.load_global", return_value=("hello", "idle")))

    async def ready(self):
        for handler in self.handlers:
            await handler()
        await asyncio.sleep(0)

    async def test_standalone_restores_status_without_agent(self):
        with patch("funtions.startup.run_agent") as agent:
            await self.ready()
            os.environ["PANEL_URL"] = "ws://localhost/ws/agent"
            await self.ready()
            os.environ.update(AGENT_TOKEN="test", PANEL_ENABLED="false")
            await self.ready()
            agent.assert_not_called()
        self.assertEqual(self.bot.naisey_status.current(), ("hello", "idle"))
        self.assertEqual(self.bot._gateway._send.await_count, 3)

    async def test_repeated_ready_starts_one_agent(self):
        os.environ.update(PANEL_URL="ws://localhost/ws/agent", AGENT_TOKEN="test")
        stop = asyncio.Event()

        async def wait_for_stop(bot):
            await stop.wait()

        with patch("funtions.startup.run_agent", side_effect=wait_for_stop) as agent:
            try:
                await self.ready()
                await self.ready()
                agent.assert_awaited_once_with(self.bot)
            finally:
                stop.set()
                await asyncio.sleep(0)
