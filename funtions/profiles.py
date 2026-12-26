"""Only the connected bot's own global view and server memberships."""
import asyncio
import base64
import binascii
import json
import re
import warnings
from io import BytesIO

import aiohttp
from PIL import Image

from funtions.customise import MAX_STATUS_LENGTH, STATES

API = "https://fluxer.com/api/v1"
MAX_FILE = 10 * 1024 * 1024
IMAGES = {"avatar": 1, "banner": 2}


class ProfileError(Exception):
    pass


def check_image(value):
    if not isinstance(value, str):
        raise ProfileError("Choose an image file.")
    prefix, _, encoded = value.partition(",")
    formats = {"data:image/" + kind + ";base64": kind.upper()
               for kind in ("jpeg", "png", "webp", "gif")}
    if prefix not in formats or len(encoded) > 4 * ((MAX_FILE + 2) // 3):
        raise ProfileError("Use a PNG, JPEG, GIF or WebP up to 10 MiB.")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_FILE:
            raise ValueError()
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw), formats=[formats[prefix]]) as picture:
                picture.verify()
    except (binascii.Error, ValueError, OSError, SyntaxError, Image.DecompressionBombError,
            Image.DecompressionBombWarning):
        raise ProfileError("Invalid or oversized image. Choose another file.") from None


def validate(scope, changes):
    allowed = {"motd", "status"} if scope == "global" else {"nick", "avatar", "banner", "bio"}
    if not isinstance(changes, dict) or not changes or changes.keys() - allowed:
        if scope == "global":
            if isinstance(changes, dict) and "nick" in changes:
                raise ProfileError("Select a server to change its nickname.")
            raise ProfileError("Use the owner helper for global images and bio.")
        raise ProfileError("Only the nickname, avatar, banner and bio can be changed for a server.")
    if "status" in changes and changes["status"] not in STATES:
        raise ProfileError("Unknown presence.")
    nick = changes.get("nick")
    if nick is not None:
        if not isinstance(nick, str) or len(nick.strip()) > 32 or any(c in nick for c in "\r\n\0"):
            raise ProfileError("Use a single line of up to 32 characters for the nickname.")
        changes["nick"] = nick.strip() or None
    for field, limit in (("bio", 320), ("motd", MAX_STATUS_LENGTH)):
        value = changes.get(field)
        if value is not None:
            if not isinstance(value, str) or len(value) > limit or "\0" in value:
                raise ProfileError(f"Use at most {limit} characters for {field}.")
            changes[field] = value.strip() or None
    for field in IMAGES:
        if changes.get(field) is not None:
            check_image(changes[field])


async def rest(bot, method, path, payload=None, *, expected=dict):
    headers = {"Authorization": "Bot " + bot._http.token, "User-Agent": "NaiseyProfiles/1.0"}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as http:
        async with http.request(method, API + path, headers=headers, json=payload,
                                allow_redirects=False) as response:
            if response.status == 429:
                raise ProfileError("Fluxer rate limit reached. Wait before trying again.")
            try:
                body = await response.json(content_type=None)
            except (UnicodeError, ValueError):
                body = None
            if response.status != 200 or not isinstance(body, expected):
                code = body.get("code") if isinstance(body, dict) else None
                if not isinstance(code, str) or not re.fullmatch(r"[A-Z_0-9]{1,70}", code):
                    code = "HTTP " + str(response.status)
                raise ProfileError(f"Fluxer rejected this request ({code}).")
            return body


async def server_list(bot):
    # READY often has properties.name, which fluxer.py 0.4.2 doesn't unpack.
    # Keep only the current Gateway memberships and their last known profile details.
    previous = getattr(bot, "_naisey_servers", {})
    servers = {}
    for guild in bot.guilds:
        key = str(guild.id)
        servers[key] = previous[key].copy() if key in previous else {
            "id": key, "name": guild.name or key, "icon": getattr(guild, "icon", None)
        }

    async def refresh():
        after = 0
        remaining = set(servers)
        while remaining:
            path = "/users/@me/guilds?limit=200"
            if after:
                path += f"&after={after}"
            page = await rest(bot, "GET", path, expected=list)
            last = after
            for guild in page:
                if not isinstance(guild, dict):
                    continue
                key = str(guild.get("id"))
                if not re.fullmatch(r"[1-9][0-9]{0,19}", key):
                    continue
                last = max(last, int(key))
                if key not in remaining:
                    continue
                title = guild.get("name")
                if isinstance(title, str) and title.strip():
                    servers[key]["name"] = title
                if "icon" in guild:
                    # A null icon means the server removed its previous image.
                    servers[key]["icon"] = guild["icon"]
                remaining.remove(key)
            if len(page) < 200 or last <= after:
                break
            after = last

    try:
        await asyncio.wait_for(refresh(), timeout=8)
    except (ProfileError, aiohttp.ClientError, asyncio.TimeoutError):
        # A temporary API failure shouldn't disable the profile editor.
        pass
    for row in servers.values():
        icon = row["icon"]
        if not isinstance(icon, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", icon):
            row["icon"] = None
    bot._naisey_servers = servers
    return sorted(servers.values(), key=lambda row: (row["name"].casefold(), row["id"]))


async def read_profile(bot, scope):
    uid = str(bot.user.id)
    query = "" if scope == "global" else "?guild_id=" + scope
    data = await rest(bot, "GET", f"/users/{uid}/profile" + query)
    user, profile = data["user"], data["user_profile"]
    if str(user["id"]) != uid or data.get("profile_limited"):
        raise ProfileError("Fluxer did not return Naisey's full profile.")
    # Server profile commands can run before the panel has initialized presence storage.
    custom_status = getattr(bot, "naisey_status", None)
    text, status = custom_status.current() if custom_status else (None, "online")
    base = {"name": user.get("global_name") or user["username"],
            "avatar": user.get("avatar"), "banner": profile.get("banner"),
            "bio": profile.get("bio"), "motd": text, "status": status}
    result = {"bot_id": uid, "scope": scope, "name": base["name"],
              "username": user["username"], "global": base, "values": base, "flags": 0,
              "motd_available": bool(custom_status and custom_status.available)}
    if scope != "global":
        member = data.get("guild_member")
        if not member:
            raise ProfileError("Fluxer did not return this membership. Refresh the server list.")
        guild = data.get("guild_member_profile") or {}
        result.update(name=member.get("nick") or result["name"],
                      flags=int(member.get("profile_flags") or 0),
                      values={"nick": member.get("nick") or None,
                              "avatar": member.get("avatar"),
                              "banner": guild.get("banner", member.get("banner")),
                              "bio": guild.get("bio")})
    return result


def check_saved(before, after, patch):
    warnings_out = []
    changed = []
    for key, requested in patch.items():
        actual = after["values"][key]
        if key in IMAGES:
            if after["flags"] & IMAGES[key]:
                changed.append(key)
            elif requested is not None:
                if not actual or actual == before["values"][key]:
                    changed.append(key)
            elif actual is not None:
                changed.append(key)
        elif key == "nick" and requested != actual:
            warnings_out.append("Fluxer didn't apply the nickname. Check Naisey's Change Nickname permission in this server.")
        elif requested != actual:
            changed.append(key)
    if changed:
        warnings_out.append("Fluxer did not confirm changes to " + ", ".join(changed) +
                            ". The preview shows the returned profile. Check server profile availability.")
    return " ".join(warnings_out)


async def dispatch(bot, body):
    if not isinstance(body, dict):
        raise ProfileError("Invalid profile request.")
    action, scope = body.get("action"), body.get("scope")
    uid = str(bot.user.id)
    if action == "list":
        return {"bot_id": uid, "guilds": await server_list(bot)}
    if body.get("bot_id") != uid:
        raise ProfileError("The connected bot changed. Reload this page.")
    if not isinstance(scope, str) or (scope != "global" and (
            not re.fullmatch(r"[1-9][0-9]{0,19}", scope) or not bot.get_guild(int(scope)))):
        raise ProfileError("Select a server Naisey belongs to.")
    if scope != "global" and action in ("server", "prefix"):
        from funtions.server_info import server_request
        return await server_request(bot, scope, action, body)
    if action in ("profile_image", "crop_animation"):
        from funtions.profile_images import crop_animation, saved_image
        if action == "profile_image":
            return await saved_image(bot, scope, body.get("field"), body.get("hash"))
        return await asyncio.to_thread(crop_animation, body.get("field"), body.get("image"), body.get("frame"))
    if action == "get":
        if scope == "global" and not bot.naisey_status.available:
            await bot.naisey_status.restore()
        return await read_profile(bot, scope)
    if action != "save":
        raise ProfileError("Unknown profile request.")
    changes = body.get("changes")
    validate(scope, changes)
    native = changes if scope != "global" else {}
    warnings_out = []
    if native:
        before = await read_profile(bot, scope)
        patch = native.copy()
        flags = before["flags"]
        for field, bit in IMAGES.items():
            if field in native:
                flags &= ~bit
        if flags != before["flags"]:
            patch["profile_flags"] = flags
        await rest(bot, "PATCH", f"/guilds/{scope}/members/@me", patch)
    if scope == "global":
        try:
            warnings_out.append(await bot.naisey_status.save(changes))
        except Exception:
            warnings_out.append("MOTD storage failed. Check the bot's PostgreSQL connection and try again.")
    result = await read_profile(bot, scope)
    if native:
        warnings_out.append(check_saved(before, result, native))
    result["warning"] = " ".join(filter(None, warnings_out))
    return result


async def handle_profile(ws, bot, data):
    ident = data.get("id")
    if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident):
        return
    try:
        result = await asyncio.wait_for(dispatch(bot, data.get("body")), timeout=36)
    except ProfileError as exc:
        result = {"error": str(exc)}
    except Exception as exc:
        result = {"error": f"Panel request failed ({type(exc).__name__}). Reload before retrying."}
    await ws.send(json.dumps({"type": "profile_result", "id": ident, "result": result}))
