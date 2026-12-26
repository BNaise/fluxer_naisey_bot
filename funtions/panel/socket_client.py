"""Shared transport for the optional agent and manager."""
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import aiohttp


@asynccontextmanager
async def connect(endpoint, token, max_size):
    url = urlsplit(endpoint)
    local = url.hostname in {"localhost", "127.0.0.1", "::1"}
    if url.scheme != "wss" and not (local and url.scheme == "ws"):
        raise ValueError("Use wss:// for remote panels")
    timeout = aiohttp.ClientTimeout(total=None, sock_connect=5)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.ws_connect(
            endpoint, headers={"Authorization": "Bearer " + token},
            heartbeat=15, max_msg_size=max_size,
        ) as socket:
            yield socket
