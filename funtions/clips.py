"""Search and send clips from the bot's two collections."""
import os
import random

import fluxer

from funtions.prevent_ping_everyone import sanitize_mass_mentions


def clip_list(title, files):
    return fluxer.Embed(
        title=title, description="\n".join(f"- {name}" for name in files), color=0x52F0EF,
    )


async def play_clip(ctx, filename, collection):
    flowery = collection == "flowery"
    folder = "files/audio/flowery_voice_clips" if flowery else "files/audio/kawkaw"
    files = os.listdir(folder)
    if not files:
        return await ctx.reply("No files in the folder!")

    filename = sanitize_mass_mentions(filename) or ""
    search = filename.lower()
    if search in {"list", "ls"}:
        embed = clip_list("Flowery clips" if flowery else "Kawkaw :3", sorted(files))
        if not flowery:
            return await ctx.reply(embed=embed)
        try:
            await ctx.author.send(embed=embed)
        except Exception:
            return await ctx.reply("Couldn't DM you - check your privacy setting allow DMs from server members.")
        return await ctx.reply("Sent you the list in DMs!")

    parts = filename.split(maxsplit=1)
    if parts and parts[0].lower() == "grep":
        if len(parts) < 2:
            return await ctx.reply(f"Usage: `{collection} grep <text>`")
        query = parts[1].lower()
        found = [f for f in sorted(files) if query in f.lower()]
        if not found:
            return await ctx.reply(f"No clips matching `{parts[1]}`.")
        embed = clip_list(f'{collection.title()} clips matching "{parts[1]}"', found)
        try:
            return await ctx.reply(embed=embed)
        except Exception:
            if len(found) <= 15:
                raise
            return await ctx.reply("Try a more specific search.")

    if filename:
        choice = next((f for f in files if search in (f.lower(), os.path.splitext(f)[0].lower())), None)
        if choice is None:
            return await ctx.reply(f"Couldn't find `{filename}` in the folder.")
    else:
        choice = random.choice(files)

    status = await ctx.reply("uploading... 🌸" if flowery else "uploading...")
    try:
        await ctx.reply(file=fluxer.File(os.path.join(folder, choice), filename=choice))
    finally:
        await status.delete()
