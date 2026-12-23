import os
import asyncio
from websockets.asyncio.client import connect

async def connect_panel():
    url = os.environ["PANEL_URL"]
    token = os.environ["AGENT_TOKEN"]

    while True:
        try:
            async with connect(
                url,
                additional_headers={
                    "Authorization": f"Bearer {token}"
                }
            ) as ws:
                print("Connected to panel!")

                while True:
                    await ws.send("heartbeat")
                    await asyncio.sleep(5)

        except Exception as e:
            print(f"Panel connection failed: {e}")
            await asyncio.sleep(10)