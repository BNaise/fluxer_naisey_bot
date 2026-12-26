"""Text and reply handling after server ownership and channel permissions are checked."""
import asyncio
import re
import time

import aiohttp

from funtions import profiles

ID = re.compile(r"[1-9][0-9]{0,19}")
HASH = re.compile(r"[a-zA-Z0-9_-]{1,128}")
REPLYABLE = (0, 19)  # DEFAULT and REPLY
AVATAR_TTL = 120


def _asset(value):
    return value if isinstance(value, str) and HASH.fullmatch(value) else None


def _name(author):
    return author.get("global_name") or author.get("username") or "Unknown"


def _matches(row, scope, cid):
    return (isinstance(row, dict) and str(row.get("channel_id")) == cid
            and str(row.get("guild_id", scope)) == scope and ID.fullmatch(str(row.get("id"))))


def _preview(row):
    text = (row.get("content") or "").strip()
    if not text:
        text = "Attachment" if row.get("attachments") else "Non-text message"
    return {"id": str(row["id"]), "author": _name(row.get("author") or {}), "content": text[:140]}


def _reply(row, scope, cid):
    ref = row.get("message_reference") or {}
    if (row.get("type") != 19 or ref.get("type", 0) != 0 or str(ref.get("channel_id")) != cid
            or str(ref.get("guild_id", scope)) != scope or not ID.fullmatch(str(ref.get("message_id")))):
        return None
    original = row.get("referenced_message")
    mid = str(ref["message_id"])
    if _matches(original, scope, cid) and str(original["id"]) == mid:
        return _preview(original)
    return {"id": mid}  # A deleted reply target has no text.


def _message(row, scope, cid, uid):
    if not _matches(row, scope, cid):
        raise profiles.ProfileError("Unexpected message from Fluxer. Refresh the channel.")
    author = row.get("author") or {}
    author_id = str(author.get("id"))
    webhook = bool(row.get("webhook_id"))
    return {
        "id": str(row["id"]), "timestamp": row.get("timestamp"), "author": _name(author),
        "author_id": author_id if ID.fullmatch(author_id) else None,
        "avatar": _asset(author.get("avatar")), "guild_avatar": None,
        "bot": bool(author.get("bot")), "mine": author_id == uid and not webhook, "webhook": webhook,
        "content": row.get("content") or "", "attachments": bool(row.get("attachments")),
        "reply": _reply(row, scope, cid), "can_reply": row.get("type", 0) in REPLYABLE,
        "mentions": {str(user["id"]): _name(user) for user in row.get("mentions") or []
                     if isinstance(user, dict) and ID.fullmatch(str(user.get("id")))},
    }


def _picture(member):
    return _asset(member.get("avatar")), bool(int(member.get("profile_flags") or 0) & 1)


def _apply_picture(message, picture):
    avatar, hidden = picture
    if hidden:
        message["avatar"] = None
    else:
        message["guild_avatar"] = avatar


async def _member_pictures(bot, scope, messages, member):
    # REST messages include the account avatar. Look up server overrides only
    # for recent authors, without fetching a roster or caching chat history.
    now = time.monotonic()
    cache = {k: v for k, v in getattr(bot, "_naisey_chat_avatars", {}).items() if v[0] > now}
    uid = str(bot.user.id)
    authors = dict.fromkeys(m["author_id"] for m in reversed(messages)
                            if m["author_id"] and not m["webhook"] and not m["mine"])

    async def lookup(author_id):
        try:
            data = await asyncio.wait_for(
                profiles.rest(bot, "GET", f"/guilds/{scope}/members/{author_id}"), timeout=1.5)
            if str((data.get("user") or {}).get("id")) == author_id:
                cache[scope, author_id] = (now + AVATAR_TTL, _picture(data))
                return
        except (profiles.ProfileError, aiohttp.ClientError, asyncio.TimeoutError):
            pass
        cache[scope, author_id] = (now + 30, (None, False))

    # Keep refreshes inexpensive even when a channel has many distinct authors.
    missing = [aid for aid in authors if (scope, aid) not in cache]
    await asyncio.gather(*(lookup(aid) for aid in missing[:6]))
    while len(cache) > 256:
        cache.pop(next(iter(cache)))
    bot._naisey_chat_avatars = cache
    for message in messages:
        author_id = message["author_id"]
        if author_id == uid and message["mine"]:
            _apply_picture(message, _picture(member))
        elif not message["webhook"] and (scope, author_id) in cache:
            _apply_picture(message, cache[scope, author_id][1])


async def history(bot, scope, channel, member):
    messages = []
    if channel["read"]:
        cid = channel["id"]
        rows = await profiles.rest(bot, "GET", f"/channels/{cid}/messages?limit=30", expected=list)
        messages = [_message(row, scope, cid, str(bot.user.id)) for row in reversed(rows[:30])]
        await _member_pictures(bot, scope, messages, member)
    return {"channel": channel, "messages": messages}


async def send(bot, scope, channel, member, body):
    cid = channel["id"]
    path = f"/channels/{cid}/messages"
    # Omitting allowed_mentions uses Fluxer's normal notifications, including replies.
    payload = {"content": body["content"]}
    original = None
    if "reply_to" in body:
        mid = body["reply_to"]
        if not channel["read"] or not isinstance(mid, str) or not ID.fullmatch(mid):
            raise profiles.ProfileError("Choose a readable message in this channel to reply to.")
        original = await profiles.rest(bot, "GET", f"{path}/{mid}")
        if (not _matches(original, scope, cid) or str(original["id"]) != mid
                or original.get("type") not in REPLYABLE):
            raise profiles.ProfileError("That message is unavailable for replies.")
        payload["message_reference"] = {"message_id": mid, "channel_id": cid, "guild_id": scope}
    sent = await profiles.rest(bot, "POST", path, payload)
    message = _message(sent, scope, cid, str(bot.user.id))
    if not message["mine"]:
        raise profiles.ProfileError("Send unconfirmed. Check the channel before retrying.")
    if original and message["reply"] and message["reply"]["id"] == str(original["id"]):
        message["reply"] = _preview(original)
    _apply_picture(message, _picture(member))
    return {"channel": channel, "message": message}
