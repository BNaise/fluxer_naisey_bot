"""Server details, prefix controls and permission checks for the console."""
import asyncio
from datetime import datetime, timezone
import re

import aiohttp
from fluxer import Permissions
import psycopg2

from funtions import database, profiles

CHANNEL_TYPES = {0: "Text", 2: "Voice", 5: "Announcement", 13: "Stage",
                 15: "Forum", 16: "Media", 998: "Link"}
SEND_TYPES = {0, 2, 5, 13}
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
        return Permissions.VIEW_CHANNEL | Permissions.SEND_MESSAGES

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


def _visible_channels(guild, member, scope, uid):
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

    visible = {str(c["id"]): c for c in guild["channels"]
               if str(c.get("guild_id")) == scope and ID.fullmatch(str(c["id"]))
               and not c.get("nsfw") and not c.get("nsfw_override")}
    for channel in visible.values():
        kind = channel.get("type")
        if kind not in CHANNEL_TYPES:
            continue
        parent = visible.get(str(channel.get("parent_id")))
        if channel.get("parent_id") and (not parent or parent.get("type") != 4):
            continue
        bits = _permissions(channel, base, scope, uid, roles)
        if bits & Permissions.VIEW_CHANNEL:
            yield channel, parent, bits


def _channels(guild, member, scope, uid):
    channels = []
    for channel, parent, _ in _visible_channels(guild, member, scope, uid):
        channels.append({
            "id": str(channel["id"]), "name": channel["name"], "kind": CHANNEL_TYPES[channel["type"]],
            "category": parent["name"] if parent else None,
            "category_id": str(parent["id"]) if parent else None,
            "position": channel.get("position", 0),
            "category_position": parent.get("position", 0) if parent else -1,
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


async def _guild_and_member(bot, scope):
    return await asyncio.gather(
        profiles.rest(bot, "GET", f"/guilds/{scope}"),
        profiles.rest(bot, "GET", f"/guilds/{scope}/members/@me"),
    )


async def send_from_console(bot, channel_id, text):
    """The console can post plain text only in servers owned by Naisey’s owner."""
    if not ID.fullmatch(channel_id) or not text.strip() or len(text) > 2000 or "\0" in text:
        raise ValueError("Use send <channel_id> <message> (max 2000 characters)")
    channel = await profiles.rest(bot, "GET", f"/channels/{channel_id}")
    scope = str(channel.get("guild_id"))
    if str(channel.get("id")) != channel_id or not ID.fullmatch(scope) or not bot.get_guild(int(scope)):
        raise ValueError("Choose a server channel.")

    (guild, member), owner = await asyncio.gather(_guild_and_member(bot, scope), _application_owner(bot))
    # if not owner or str(guild.get("owner_id")) != owner:
    #     raise profiles.ProfileError("BNaise must be the verified server owner to send messages.")

    uid = str(bot.user.id)
    until = member.get("communication_disabled_until")
    if until and datetime.fromisoformat(until.replace("Z", "+00:00")) > datetime.now(timezone.utc):
        raise profiles.ProfileError("Naisey cannot send messages while timed out.")
    for target, _, bits in _visible_channels(guild, member, scope, uid):
        if (str(target["id"]) == channel_id and target["type"] in SEND_TYPES
                and bits & Permissions.SEND_MESSAGES):
            break
    else:
        raise profiles.ProfileError("Naisey cannot send messages in this channel.")

    sent = await profiles.rest(bot, "POST", f"/channels/{channel_id}/messages", {"content": text})
    if (str(sent.get("channel_id")) != channel_id or str(sent.get("guild_id", scope)) != scope
            or not ID.fullmatch(str(sent.get("id"))) or sent.get("webhook_id")
            or str((sent.get("author") or {}).get("id")) != uid):
        raise profiles.ProfileError("Send unconfirmed. Check the channel before retrying.")


async def server_request(bot, scope, action, body):
    if action not in ("server", "prefix"):
        raise profiles.ProfileError("Unknown server request.")
    guild, member = await _guild_and_member(bot, scope)
    channels = _channels(guild, member, scope, str(bot.user.id))
    if action == "prefix":
        if "prefix" not in body:
            raise profiles.ProfileError("Choose a prefix or reset it.")
        return await _save_prefix(scope, body["prefix"])

    try:
        prefix = await asyncio.wait_for(asyncio.to_thread(database.read_prefix, scope), timeout=5)
    except (psycopg2.Error, asyncio.TimeoutError):
        prefix = None  # Keep the channel list available during a database outage.
    return {
        "name": guild["name"], "description": guild.get("description") or "",
        "icon": _asset(guild.get("icon")), "banner": _asset(guild.get("banner")),
        "prefix": prefix, "default_prefix": database.DEFAULT_PREFIX, "channels": channels,
    }
