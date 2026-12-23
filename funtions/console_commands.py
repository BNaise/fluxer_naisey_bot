"""Explicit bot commands only; no shell execution or arbitrary Python."""
import asyncio
import json
import os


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
        await bot.change_presence(status=status, activity=activity)
        return f'Presence set to {status}.'
    if action == 'send':
        parts = args.split(maxsplit=1)
        if len(parts) != 2 or not parts[0].isascii() or not parts[0].isdigit() or len(parts[1]) > 2000:
            raise ValueError('Use send <channel_id> <message> (max 2000 characters)')
        channel_id, text = parts
        allowed = {i.strip() for i in os.getenv('PANEL_SEND_CHANNELS', '').split(',') if i.strip()}
        if channel_id not in allowed:
            raise ValueError('Channel is not enabled in PANEL_SEND_CHANNELS')
        from fluxer import AllowedMentions
        channel = await bot.fetch_channel(channel_id)
        await channel.send(text, allowed_mentions=AllowedMentions.none())
        return f'Message sent to channel {channel_id}.'
    raise ValueError('Unknown command')


async def receive_console(ws, bot, latency):
    # Called once per heartbeat iteration, replacing the one-second sleep.
    try:
        raw = await asyncio.wait_for(ws.recv(), 1)
    except TimeoutError:
        return
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return
    if not isinstance(data, dict) or data.get('type') != 'console_command':
        return
    ident, action, args = (data.get(k) for k in ('id', 'action', 'args'))
    if not all(isinstance(x, str) for x in (ident, action, args)) or len(args) > 2100:
        return
    try:
        message = await asyncio.wait_for(execute(bot, action, args, latency), 8)
        ok = True
    except ValueError as exc:
        ok, message = False, str(exc)[:300]
    except TimeoutError:
        ok, message = False, 'Command timed out; outcome unknown.'
    except Exception as exc:
        ok, message = False, f'Command failed ({type(exc).__name__}).'
    await ws.send(json.dumps({'type': 'console_result', 'id': ident, 'ok': ok, 'message': message}))
