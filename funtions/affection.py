"""Shared message selection for affection commands."""
import asyncio
import json
import logging
import os
import random
import re
from pathlib import Path

from dotenv import load_dotenv
from fluxer import File

from funtions import database
from funtions.prevent_ping_everyone import is_everyone_or_here, sanitize_mass_mentions

load_dotenv()
log = logging.getLogger(__name__)
FILES = Path(__file__).resolve().parents[1] / "files"
MENTION = re.compile(r"<@!?(\d+)>")

with (FILES / "messages.json").open(encoding="utf-8") as f:
    MESSAGES = json.load(f)
with open(os.getenv("EMOJI_FILE", FILES / "main_emojis.json"), encoding="utf-8") as f:
    EMOJIS = json.load(f)


def mentioned_users(ctx, who):
    """Use typed order, ignoring duplicate and implicit reply mentions."""
    users = {str(user.id): user for user in ctx.mentions}
    return [users[uid] for uid in dict.fromkeys(MENTION.findall(who)) if uid in users]


def join_mentions(users):
    names = [user.mention for user in users]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def render(templates, key, values, count=1):
    line = templates[key]
    if isinstance(line, list):
        line = random.choice(line)
    if isinstance(line, str):
        line = {"text": line}
    many = count > 1
    fields = {
        "is_or_are": "are" if many else "is",
        "isnt": "aren't" if many else "isn't",
        "more": " guys " if many else " ",
        "count": count,
        **values,
    }
    return line["text"].format(**fields), line.get("file")


async def returned_targets(bot, ctx, name, users):
    ids = [str(u.id) for u in users if u.id not in (ctx.author.id, bot.user.id)]
    if not ids:
        return set()
    scope = ctx.guild.id if ctx.guild else f"dm-{ctx.channel_id}"
    try:
        return await asyncio.to_thread(database.record_affection, scope, name, ctx.author.id, ids)
    except Exception as exc:
        log.warning("Could not record %s (%s)", name, type(exc).__name__)
        return set()


async def replies(bot, ctx, who, name, values):
    templates = MESSAGES[name]
    if not who:
        return [render(templates, "no_target", values)]
    if is_everyone_or_here(who):
        here = who.lower() == "@here"
        values["everyone"] = "everyone here" if here else "everyone"
        values["everyone_note"] = "everyone (here)" if here else "everyone"
        return [render(templates, "everyone", values)]

    # Keep free-form names intact, including text mixed with mentions.
    users = mentioned_users(ctx, who)
    rest = MENTION.sub("", who)
    if not users or re.sub(r"\band\b|[\s,&]+", "", rest, flags=re.I):
        values["target"] = sanitize_mass_mentions(who)
        return [render(templates, "messages", values, max(1, len(users)))]
    if len(users) == 1:
        if users[0].id == bot.user.id:
            return [render(templates, "to_bot", values)]
        if users[0].id == ctx.author.id:
            return [render(templates, "to_self", values)]

    returned = set()
    if templates.get("reciprocal"):
        returned = await returned_targets(bot, ctx, name, users)

    # Keep new and returned actions distinct, even within the same message.
    lines = []
    for is_return, single, group in ((False, "messages", "group"),
                                     (True, "reciprocal", "reciprocal_group")):
        targets = [u for u in users if (str(u.id) in returned) == is_return]
        if targets:
            key = group if len(targets) > 1 and templates.get(group) else single
            values["target"] = join_mentions(targets)
            lines.append(render(templates, key, values, len(targets)))
    return lines


async def affection(bot, ctx, who, name, **extra):
    values = {**EMOJIS, **extra, "user": ctx.author.mention}
    lines = await replies(bot, ctx, (who or "").strip(), name, values)
    message = "\n".join(text for text, _ in lines)
    files = list(dict.fromkeys(path for _, path in lines if path))
    if not files:
        return await ctx.reply(message)
    status = await ctx.reply("Uploading...")
    try:
        if len(files) == 1:
            await ctx.reply(message, file=File(files[0]))
        else:
            await ctx.reply(message, files=[File(path) for path in files])
    finally:
        await status.delete()
