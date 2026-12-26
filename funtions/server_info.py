"""Server details and text chat for the authenticated panel administrator."""
import asyncio
from datetime import datetime, timezone
import re

import aiohttp
from fluxer import Permissions
import psycopg2

from funtions import chat_messages, database, profiles

CHANNEL_TYPES = {0: "Text", 2: "Voice", 5: "Announcement", 13: "Stage",
                 15: "Forum", 16: "Media", 998: "Link"}
CHAT_TYPES = {0, 2, 5, 13}
ID = re.compile(r"[1-9][0-9]{0,19}")
ASSET = re.compile(r"[a-zA-Z0-9_-]{1,128}")
ACCESS_ERROR = "Naisey couldn't verify access. Reload the server."


def _asset(value):
    return value if isinstance(value, str) and ASSET.fullmatch(value) else None


def _mask(value):
    if not re.fullmatch(r"[0-9]{1,32}", str(value)):
        raise profiles.ProfileError(ACCESS_ERROR)
    return int(value)


def _permissions(channel, base, scope, uid, roles):
    if base & Permissions.ADMINISTRATOR:
        return Permissions.VIEW_CHANNEL | Permissions.READ_MESSAGE_HISTORY | Permissions.SEND_MESSAGES

    # Apply @everyone, all matching roles together, then the bot's own overwrite.
    allow, deny = [0, 0, 0], [0, 0, 0]
    for rule in channel.get("permission_overwrites", []):
        target = str(rule["id"])
        if rule["type"] == 0 and target in roles:
            step = 0 if target == scope else 1
        elif rule["type"] == 1 and target == uid:
            step = 2
        else:
            continue
        allow[step] |= _mask(rule["allow"])
        deny[step] |= _mask(rule["deny"])
    for removed, added in zip(deny, allow):
        base = (base & ~removed) | added
    return base


def _channels(guild, member, scope, uid):
    if (str(guild.get("id")) != scope or guild.get("visiting")
            or str(member["user"]["id"]) != uid or not isinstance(member.get("roles"), list)):
        raise profiles.ProfileError(ACCESS_ERROR)
    if guild.get("nsfw") or guild.get("nsfw_level") not in (None, 0):
        raise profiles.ProfileError("This server is age-restricted.")

    roles = {scope, *map(str, member["roles"])}
    masks = {str(role["id"]): role["permissions"] for role in guild["roles"]}
    if not roles.issubset(masks):
        raise profiles.ProfileError(ACCESS_ERROR)
    base = int(Permissions.ADMINISTRATOR) if str(guild.get("owner_id")) == uid else 0
    for role in roles:
        base |= _mask(masks[role])
    until = member.get("communication_disabled_until")
    timed_out = bool(until and datetime.fromisoformat(until.replace("Z", "+00:00")) > datetime.now(timezone.utc))

    # Get Guild already filters by visibility. Never accept a client-supplied
    # channel outside this particular guild's fresh list, even for admins.
    visible = {str(c["id"]): c for c in guild["channels"]
               if str(c.get("guild_id")) == scope and ID.fullmatch(str(c["id"]))
               and not c.get("nsfw") and not c.get("nsfw_override")}
    channels = []
    for cid, channel in visible.items():
        kind = channel.get("type")
        if kind not in CHANNEL_TYPES:
            continue
        parent = visible.get(str(channel.get("parent_id")))
        if channel.get("parent_id") and (not parent or parent.get("type") != 4):
            continue
        bits = _permissions(channel, base, scope, uid, roles)
        if not bits & Permissions.VIEW_CHANNEL:
            continue
        chat = kind in CHAT_TYPES
        # Fluxer enforces its own date boundary for limited history.
        history = bool(bits & Permissions.READ_MESSAGE_HISTORY or guild.get("message_history_cutoff"))
        channels.append({
            "id": cid, "name": channel["name"], "kind": CHANNEL_TYPES[kind],
            "category": parent["name"] if parent else None,
            "category_id": str(parent["id"]) if parent else None,
            "position": channel.get("position", 0),
            "category_position": parent.get("position", 0) if parent else -1,
            "chat": chat, "read": chat and history,
            "send": chat and not timed_out and bool(bits & Permissions.SEND_MESSAGES),
        })
    return sorted(channels, key=lambda c: (c["category_position"], c["category_id"] or "",
                                           c["position"], int(c["id"])))


async def _application_owner(bot):
    """Verify the connected application independently of the browser and bot operators."""
    try:
        app = await profiles.rest(bot, "GET", "/applications/@me")
    except (profiles.ProfileError, aiohttp.ClientError, asyncio.TimeoutError):
        return None
    owner = app.get("owner")
    if str(app.get("id")) != str(bot.user.id) or not isinstance(owner, dict):
        return None
    owner_id = str(owner.get("id"))
    return owner_id if ID.fullmatch(owner_id) else None


async def _save_prefix(scope, value):
    if value is None:
        value = database.DEFAULT_PREFIX
    if (not isinstance(value, str) or not 1 <= len(value) <= 16
            or any(c.isspace() or not c.isprintable() for c in value)):
        raise profiles.ProfileError("Use 1–16 visible characters without spaces.")
    try:
        await asyncio.to_thread(database.set_prefix, scope, value)
    except psycopg2.Error:
        raise profiles.ProfileError("Could not save the prefix. Check PostgreSQL.") from None
    return {"prefix": value}


async def server_request(bot, scope, action, body):
    uid = str(bot.user.id)
    cid = body.get("channel_id")
    content = body.get("content")
    if action in ("messages", "send_message") and (not isinstance(cid, str) or not ID.fullmatch(cid)):
        raise profiles.ProfileError("Choose a server channel.")
    if action == "send_message" and (not isinstance(content, str) or not content.strip()
                                     or len(content) > 2000 or "\0" in content):
        raise profiles.ProfileError("Enter a message of up to 2,000 characters.")

    # Check both live owners on every read and send. Prefix changes are independent.
    requests = [profiles.rest(bot, "GET", f"/guilds/{scope}"),
                profiles.rest(bot, "GET", f"/guilds/{scope}/members/@me")]
    if action != "prefix":
        requests.append(_application_owner(bot))
    guild, member, *owners = await asyncio.gather(*requests)
    channels = _channels(guild, member, scope, uid)
    if action == "prefix":
        if "prefix" not in body:
            raise profiles.ProfileError("Choose a prefix or reset it.")
        return await _save_prefix(scope, body["prefix"])

    server_owner = str(guild.get("owner_id"))
    if not owners[0] or not ID.fullmatch(server_owner):
        access = "unverified"
    else:
        access = "owner" if server_owner == owners[0] else "other"
    if action == "server":
        if access != "owner":
            for channel in channels:
                channel.update(chat=False, read=False, send=False)
        try:
            prefix = await asyncio.wait_for(asyncio.to_thread(database.read_prefix, scope), timeout=5)
        except (psycopg2.Error, asyncio.TimeoutError):
            prefix = None  # Keep the channel browser available during a database outage.
        return {
            "name": guild["name"], "description": guild.get("description") or "",
            "chat_access": access,
            "icon": _asset(guild.get("icon")), "banner": _asset(guild.get("banner")),
            "prefix": prefix, "default_prefix": database.DEFAULT_PREFIX, "channels": channels,
        }

    if access == "unverified":
        raise profiles.ProfileError("Could not verify chat ownership. Reload the server.")
    if access != "owner":
        raise profiles.ProfileError(
            "BNaise must be the server owner to use panel chat. Administrator permission alone is insufficient."
        )
    channel = next((c for c in channels if c["id"] == cid), None)
    if not channel or not channel["chat"]:
        raise profiles.ProfileError("This channel is unavailable. Reload the server.")
    if action == "messages":
        return await chat_messages.history(bot, scope, channel, member)
    if action != "send_message" or not channel["send"]:
        raise profiles.ProfileError("Naisey cannot send messages in this channel.")
    return await chat_messages.send(bot, scope, channel, member, body)
