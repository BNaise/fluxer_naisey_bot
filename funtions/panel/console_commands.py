"""Explicit bot commands only; no shell execution or arbitrary Python."""
import asyncio
import json
import re

from funtions import profiles


async def execute(bot, action, args, latency):
    if action == 'ping':
        return 'Pong! Gateway latency: ' + (f'{latency} ms' if latency is not None else 'not measured yet')
    if action == 'stats':
        return f'Servers: {len(bot.guilds)} | Members: {sum(g.member_count or 0 for g in bot.guilds)}'
    if action == 'presence':
        parts = args.split(maxsplit=1)
        if not parts or parts[0] not in {'online', 'idle', 'dnd'}:
            raise ValueError('Use presence online|idle|dnd [text]')
        status = parts[0]
        activity = parts[1] if len(parts) == 2 else None
        if activity and len(activity) > 128:
            raise ValueError('Status text must be at most 128 characters')
        warning = await bot.naisey_motd.save({'motd': activity, 'status': status})
        return warning or f'Presence sent ({status}).'
    if action == 'send':
        parts = args.split(maxsplit=1)
        if len(parts) != 2 or not re.fullmatch(r"[1-9][0-9]{0,19}", parts[0]) or len(parts[1]) > 2000:
            raise ValueError('Use send <channel_id> <message> (max 2000 characters)')
        channel_id, text = parts
        # Resolve the server from Fluxer, then use the same checks as the chat tab.
        channel = await profiles.rest(bot, "GET", f"/channels/{channel_id}")
        if str(channel.get("id")) != channel_id or not channel.get("guild_id"):
            raise ValueError("Choose a server channel.")
        await profiles.dispatch(bot, {
            "action": "send_message", "scope": str(channel["guild_id"]),
            "bot_id": str(bot.user.id), "channel_id": channel_id, "content": text,
        })
        return f'Message sent to channel {channel_id}.'
    raise ValueError('Unknown command')


async def receive_console(ws, bot, latency):
    # This is the only reader for the agent socket.
    try:
        raw = await asyncio.wait_for(ws.recv(), 1)
    except TimeoutError:
        return
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return
    if not isinstance(data, dict):
        return
    if data.get('type') == 'profile_request':
        await profiles.handle_profile(ws, bot, data)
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
    await ws.send(json.dumps({'type': 'console_result', 'id': ident, 'ok': ok, 'message': message}))
