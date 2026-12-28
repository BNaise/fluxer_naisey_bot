"""Server owners and administrators can edit Naisey's profile in their own server."""
import asyncio
import base64
import mimetypes

import aiohttp
from fluxer import Permissions
from yarl import URL

from funtions import profiles


async def _can_edit(bot, scope, author_id):
    """Check live ownership and roles so role removals take effect on the next command."""
    guild = await profiles.rest(bot, "GET", f"/guilds/{scope}")
    if str(guild.get("id")) != scope or not guild.get("owner_id"):
        raise profiles.ProfileError("I couldn't verify this server's owner. Please try again later.")
    if str(guild["owner_id"]) == author_id:
        return True

    member = await profiles.rest(bot, "GET", f"/guilds/{scope}/members/{author_id}")
    user = member.get("user")
    if (not isinstance(user, dict) or str(user.get("id")) != author_id
            or not isinstance(member.get("roles"), list) or not isinstance(guild.get("roles"), list)):
        raise profiles.ProfileError("I couldn't verify your server permissions. Please try again later.")

    role_ids = {str(role_id) for role_id in member["roles"]}
    role_ids.add(scope)  # Fluxer's @everyone role has the server's ID.
    for role in guild["roles"]:
        if not isinstance(role, dict) or str(role.get("id")) not in role_ids:
            continue
        bits = str(role.get("permissions", ""))
        if bits.isdecimal() and int(bits) & Permissions.ADMINISTRATOR:
            return True
    return False


async def download_image(attachment):
    """Read a signed Fluxer attachment without sending any bot credentials."""
    if not 0 < attachment.size <= profiles.MAX_FILE:
        raise profiles.ProfileError("Attach one image up to 10 MiB.")
    try:
        url = URL(attachment.url, encoded=True)
        valid = (url.scheme == "https" and url.raw_authority == "fluxerusercontent.com"
                 and url.path.startswith("/attachments/") and ".." not in url.path.split("/"))
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise profiles.ProfileError("Please upload the image directly to Fluxer.")

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
        async with session.get(url, allow_redirects=False) as response:
            if response.status != 200:
                raise profiles.ProfileError("I couldn't download the attachment. Please re-upload it.")
            if (response.content_length or 0) > profiles.MAX_FILE:
                raise profiles.ProfileError("Choose an image up to 10 MiB.")
            data = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                if len(data) + len(chunk) > profiles.MAX_FILE:
                    raise profiles.ProfileError("Choose an image up to 10 MiB.")
                data.extend(chunk)
            mime = response.content_type
            if mime == "application/octet-stream":
                mime = attachment.content_type
                if not mime or mime == "application/octet-stream":
                    mime = mimetypes.guess_type(attachment.filename)[0]
    if mime not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
        raise profiles.ProfileError("Attach a PNG, JPEG, WebP or GIF image.")
    return mime, data


async def _image(attachment):
    mime, data = await download_image(attachment)
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


async def _apply(bot, ctx, command, value):
    scope = str(ctx.guild.id)
    field = "nick" if command == "nickname" else command
    reset = value.casefold() == "reset"
    if reset:
        if ctx.attachments:
            return "Please send reset without an attachment."
    elif field in profiles.IMAGES:
        if value.casefold() != "set" or len(ctx.attachments) != 1:
            return f"Attach one image with `{command} set`, or use `{command} reset`."
    elif not value or ctx.attachments:
        return f"Send text after `{command}`, or use `{command} reset`."

    if not await _can_edit(bot, scope, str(ctx.author.id)):
        return "Only this server's owner and administrators can change my profile here."

    if reset:
        value = None
    elif field in profiles.IMAGES:
        value = await _image(ctx.attachments[0])
    result = await profiles.dispatch(bot, {
        "action": "save", "bot_id": str(bot.user.id), "scope": scope,
        "changes": {field: value},
    })
    if result.get("warning"):
        if field == "nick":
            return "Fluxer didn't apply my nickname. Check my Change Nickname permission here."
        return f"Fluxer didn't confirm my {command} change. Check whether server profiles are available here."
    if reset:
        label = "name" if field == "nick" else command
        return f"I'm using my global {label} in this server again."
    return f"Updated my {command} in this server!"


async def edit_server_profile(bot, ctx, command):
    # fluxer.py also matches partial names, e.g. 'biology' would invoke 'bio'.
    invocation = await bot.get_prefix(ctx) + command
    args = ctx.content[len(invocation):]
    if not ctx.content.startswith(invocation) or (args and not args[0].isspace()):
        return
    if ctx.guild is None:
        return await ctx.reply("Use this command in a server you own or administer.")

    try:
        message = await asyncio.wait_for(_apply(bot, ctx, command, args.strip()), timeout=45)
    except profiles.ProfileError as exc:
        message = str(exc)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        message = "I couldn't confirm the change. Check my server profile before retrying."
    await ctx.reply(message)
