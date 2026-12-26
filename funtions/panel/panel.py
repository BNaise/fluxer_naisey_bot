import os
import asyncio
import logging
import json
import sys
import time
from collections import deque
from websockets.asyncio.client import connect
from fluxer.gateway import Gateway
from funtions.panel.console_commands import receive_console
from funtions.customise import install_custom_status

start_time = time.monotonic()

log_queue = deque(maxlen=500)

class PanelStream:
    def __init__(self, stream):
        self.stream = stream

    def write(self, text):
        self.stream.write(text)

        if text.strip():
            log_queue.append(text.rstrip())

        return len(text)

    def flush(self):
        self.stream.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


sys.stdout = PanelStream(sys.stdout)
sys.stderr = PanelStream(sys.stderr)

class PanelLogHandler(logging.Handler):
    def emit(self, record):
        log_queue.append(self.format(record))


handler = PanelLogHandler()
handler.setFormatter(
    logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s"
    )
)

logging.getLogger().addHandler(handler)
logging.getLogger().setLevel(logging.INFO)

gateway_latency = None
_original_heartbeat = Gateway._send_heartbeat


async def tracked_heartbeat(self):
    global gateway_latency

    start = time.monotonic()
    await _original_heartbeat(self)

    async def measure():
        global gateway_latency

        while not self._last_heartbeat_ack:
            if not self.is_connected or time.monotonic() - start > 10:
                gateway_latency = None
                return

            await asyncio.sleep(0.01)

        gateway_latency = round((time.monotonic() - start) * 1000)

    asyncio.create_task(measure())


Gateway._send_heartbeat = tracked_heartbeat

async def report_panel(ws, bot):
    # Continue heartbeats while profile images are uploading.
    while True:
        await ws.send("heartbeat")
        await ws.send(json.dumps({
            "type": "stats", "uptime": int(time.monotonic() - start_time),
            "servers": len(bot.guilds), "latency": gateway_latency,
            "members": sum(g.member_count or 0 for g in bot.guilds)
        }))
        while log_queue:
            await ws.send(json.dumps({"type": "log", "message": log_queue.popleft()}))
        await asyncio.sleep(1)


async def read_panel(ws, bot):
    while True:
        await receive_console(ws, bot, gateway_latency)


async def connect_panel(bot):
    url = os.environ["PANEL_URL"]
    token = os.environ["AGENT_TOKEN"]
    await install_custom_status(bot).restore()

    while True:
        try:
            async with connect(
                url,
                max_size=28 * 1024 * 1024,
                additional_headers={"Authorization": f"Bearer {token}"}
            ) as ws:
                print("Connected to panel!")
                tasks = [asyncio.create_task(fn(ws, bot)) for fn in (report_panel, read_panel)]
                try:
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        except Exception as e:
            print(f"Panel connection failed: {e}")
            await asyncio.sleep(10)
