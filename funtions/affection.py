import json
import os
import random

from fluxer import File
from funtions import prevent_ping_everyone
from dotenv import load_dotenv

load_dotenv()

with open("files/messages.json", encoding="utf-8") as f:
    MESSAGES = json.load(f)

with open(os.getenv("EMOJI_FILE", "files/main_emojis.json"), encoding="utf-8") as f:
    EMOJIS = json.load(f)

async def affection(bot, ctx, who, name, variant="messages", **extra):
    text = MESSAGES[name]
    values = {**EMOJIS, **extra, "user": ctx.author.mention}

    if prevent_ping_everyone.is_everyone_or_here(who):
        here = who.strip().lower() == "@here"
        key = "everyone"
        values["everyone"] = "everyone here" if here else "everyone"
        values["everyone_note"] = "everyone (here)" if here else "everyone"
    elif not who:
        key = "no_target"
    elif who == bot.user.mention:
        key = "to_bot"
    elif who == ctx.author.mention:
        key = "to_self"
    else:
        key = variant
        values["target"] = prevent_ping_everyone.sanitize_mass_mentions(who)

    line = text[key]
    if isinstance(line, list):
        line = random.choice(line)

    # A line can be plain text, or {"text": ..., "file": ...}
    if isinstance(line, dict):
        status = await ctx.reply("Uploading...")
        await ctx.reply(line["text"].format(**values), file=File(line["file"]))
        await status.delete()
    else:
        await ctx.reply(line.format(**values))