"""Explicit bot commands only; no shell execution or arbitrary Python."""
import asyncio
import json
import re

from funtions import profiles, server_info
from funtions.customise import MAX_STATUS_LENGTH, STATES


async def execute(bot, action, args, latency):
    if action == 'ping':
        return 'Pong! Gateway latency: ' + (f'{latency} ms' if latency is not None else 'not measured yet')
    if action == 'stats':
        return f'Servers: {len(bot.guilds)} | Members: {sum(g.member_count or 0 for g in bot.guilds)}'
    if action == 'presence':
        parts = args.split(maxsplit=1)
        if not parts or parts[0] not in STATES:
            raise ValueError('Use presence online|idle|dnd [text]')
        status = parts[0]
        activity = parts[1] if len(parts) == 2 else None
        if activity and len(activity) > MAX_STATUS_LENGTH:
            raise ValueError(f'Status text must be at most {MAX_STATUS_LENGTH} characters')
        warning = await bot.naisey_status.save({'motd': activity, 'status': status})
        return warning or f'Presence sent ({status}).'
    if action == 'send':
        parts = args.split(maxsplit=1)
        if len(parts) != 2:
            raise ValueError('Use send <channel_id> <message> (max 2000 characters)')
        channel_id, text = parts
        await server_info.send_from_console(bot, channel_id, text)
        return f'Message sent to channel {channel_id}.'
    raise ValueError('Unknown command')


async def receive_console(ws, bot, latency):
    # This is the only reader for the agent socket.
    raw = await ws.receive_str()
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return
    if not isinstance(data, dict):
        return
    if data.get('type') == 'profile_request':
        await handle_profile(ws, bot, data)
        return
    if data.get('type') != 'console_command':
        return
    ident, action, args = (data.get(k) for k in ('id', 'action', 'args'))
    if not all(isinstance(x, str) for x in (ident, action, args)) or len(args) > 2100:
        return
    try:
        message = await asyncio.wait_for(execute(bot, action, args, latency), 8)
        ok = True
    except (ValueError, profiles.ProfileError) as exc:
        ok, message = False, str(exc)[:300]
    except TimeoutError:
        ok, message = False, 'Command timed out; outcome unknown.'
    except Exception as exc:
        ok, message = False, f'Command failed ({type(exc).__name__}).'
    await ws.send_json({'type': 'console_result', 'id': ident, 'ok': ok, 'message': message})


async def handle_profile(ws, bot, data):
    ident = data.get("id")
    if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident):
        return
    try:
        result = await asyncio.wait_for(profiles.dispatch(bot, data.get("body")), timeout=36)
    except profiles.ProfileError as exc:
        result = {"error": str(exc)}
    except Exception as exc:
        result = {"error": f"Panel request failed ({type(exc).__name__}). Reload before retrying."}
    await ws.send_json({"type": "profile_result", "id": ident, "result": result})
