"""Optional dashboard agent. Importing this module has no runtime hooks."""
import asyncio
import logging
import os
import sys
import time
from collections import deque
from contextlib import contextmanager, redirect_stderr, redirect_stdout

from funtions.panel.console_commands import receive_console
from funtions.panel.socket_client import connect


class PanelStream:
    def __init__(self, stream, queue):
        self.stream = stream
        self.queue = queue

    def write(self, text):
        written = self.stream.write(text)
        if text.strip():
            self.queue.append(text.rstrip())
        return written

    def __getattr__(self, name):
        return getattr(self.stream, name)


class PanelLogHandler(logging.Handler):
    def __init__(self, queue):
        super().__init__()
        self.queue = queue

    def emit(self, record):
        self.queue.append(self.format(record))


@contextmanager
def capture_logs(queue):
    root = logging.getLogger()
    previous = root.level
    handler = PanelLogHandler(queue)
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    try:
        with redirect_stdout(PanelStream(sys.stdout, queue)), redirect_stderr(PanelStream(sys.stderr, queue)):
            yield
    finally:
        root.removeHandler(handler)
        root.setLevel(previous)
        handler.close()


class Agent:
    def __init__(self, bot):
        self.bot = bot
        self.started = time.monotonic()
        self.logs = deque(maxlen=500)
        self.latency = None
        self.measurement = None

    async def measure(self, gateway, start):
        while not gateway._last_heartbeat_ack:
            if not gateway.is_connected or time.monotonic() - start > 10:
                self.latency = None
                return
            await asyncio.sleep(0.01)
        self.latency = round((time.monotonic() - start) * 1000)

    @contextmanager
    def track_latency(self):
        gateway = self.bot._gateway
        original = gateway._send_heartbeat

        async def heartbeat():
            start = time.monotonic()
            await original()
            if self.measurement:
                self.measurement.cancel()
            self.measurement = asyncio.create_task(self.measure(gateway, start))

        gateway._send_heartbeat = heartbeat
        try:
            yield
        finally:
            gateway._send_heartbeat = original
            if self.measurement:
                self.measurement.cancel()

    async def report(self, ws):
        while True:
            await ws.send_str("heartbeat")
            await ws.send_json({
                "type": "stats", "uptime": int(time.monotonic() - self.started),
                "servers": len(self.bot.guilds), "latency": self.latency,
                "members": sum(g.member_count or 0 for g in self.bot.guilds),
            })
            while self.logs:
                await ws.send_json({"type": "log", "message": self.logs.popleft()})
            await asyncio.sleep(1)

    async def read(self, ws):
        while True:
            await receive_console(ws, self.bot, self.latency)

    async def serve(self, ws):
        tasks = [asyncio.create_task(fn(ws)) for fn in (self.report, self.read)]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def connect_panel(bot):
    agent = Agent(bot)
    url = os.environ["PANEL_URL"]
    token = os.environ["AGENT_TOKEN"]
    with agent.track_latency(), capture_logs(agent.logs):
        while True:
            try:
                async with connect(url, token, max_size=28 * 1024 * 1024) as ws:
                    print("Connected to panel!")
                    await agent.serve(ws)
            except Exception as exc:
                print("Panel connection failed:", type(exc).__name__)
                await asyncio.sleep(10)
