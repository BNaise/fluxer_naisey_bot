"""Run this instead of bot.py. Only manages its own child process."""
import asyncio
import json
import os
from pathlib import Path
import signal
import sys
from urllib.parse import urlsplit

from dotenv import load_dotenv
from websockets.asyncio.client import connect

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
url = urlsplit(os.environ["PANEL_URL"])
if url.scheme != "wss" and not (
    url.scheme == "ws" and url.hostname in {"localhost", "127.0.0.1", "::1"}
):
    raise ValueError("Use wss:// for remote panels")
endpoint = url._replace(path="/ws/manager", query="", fragment="").geturl()
token = os.environ["MANAGER_TOKEN"]
if len(token) < 32 or token == os.getenv("AGENT_TOKEN"):
    raise ValueError("Use a separate random MANAGER_TOKEN of at least 32 characters")

child = None


def running():
    return child is not None and child.returncode is None


async def start():
    global child
    if not running():
        child_env = os.environ.copy()
        child_env.pop("MANAGER_TOKEN", None)
        child = await asyncio.create_subprocess_exec(
            sys.executable, "-u", str(ROOT / "bot.py"), cwd=ROOT, env=child_env
        )


async def stop():
    if running():
        try:
            child.terminate()
            await asyncio.wait_for(child.wait(), timeout=10)
        except asyncio.TimeoutError:
            try:
                child.kill()
            except ProcessLookupError:
                pass
        except ProcessLookupError:
            pass
        await child.wait()


async def serve(ws, shutdown):
    reply = None
    while not shutdown.is_set():
        await ws.send(json.dumps({
            "running": running(), "exit": child.returncode if child else None,
            "reply": reply
        }))
        reply = None
        try:
            message = json.loads(await asyncio.wait_for(ws.recv(), 2))
        except asyncio.TimeoutError:
            continue
        action = message.get("action")
        if action not in ("start", "stop", "restart") or shutdown.is_set():
            continue
        if action in ("stop", "restart"):
            await stop()
        if action in ("start", "restart") and not shutdown.is_set():
            await start()
        reply = message["id"]


async def main():
    shutdown = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            asyncio.get_running_loop().add_signal_handler(sig, shutdown.set)
        except NotImplementedError:
            pass
    try:
        await start()
        while not shutdown.is_set():
            try:
                async with connect(
                    endpoint, additional_headers={"Authorization": "Bearer " + token},
                    open_timeout=5, close_timeout=2, ping_interval=10, ping_timeout=10,
                    max_size=2048
                ) as ws:
                    await serve(ws, shutdown)
            except Exception as exc:
                print("Panel manager disconnected:", type(exc).__name__, flush=True)
                try:
                    await asyncio.wait_for(shutdown.wait(), 5)
                except asyncio.TimeoutError:
                    pass
    finally:
        await stop()


if __name__ == "__main__":
    asyncio.run(main())
