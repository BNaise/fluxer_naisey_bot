"""Shared input handling and rendering for pet and petmix."""
import asyncio
import io
import re

import aiohttp
import fluxer

from funtions import multi_pet_gif, pet_gif


def targets_for(ctx, args, mix):
    if ctx.attachments:
        return [a.url for a in ctx.attachments[:10]], "the images" if mix else "the image(s)"
    if ctx.mentions:
        if mix and len(ctx.mentions) == 1:
            raise ValueError("Mention more than one user (or attach multiple images) to mix pet :3")
        mentions = {str(m.id): m for m in ctx.mentions}
        ids = re.findall(r'<@!?(\d+)>', ctx.content)[:10]
        users = [mentions[i] for i in ids if i in mentions]
        if users:
            names = [user.mention for user in users]
            label = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
            return [user.avatar_url for user in users], label
    elif not mix and (not args or args.isdigit()):
        return [ctx.author.avatar_url], "themselves"
    if mix:
        raise ValueError("Attach images or mention multiple users to pet :3")
    raise ValueError("Mention someone, attach an image, or type nothing to pet yourself :3")


async def render(source, speed, filename, make):
    output = io.BytesIO()
    await asyncio.to_thread(make, source, output, speed)
    output.seek(0)
    return fluxer.File(output, filename=filename)


async def make_files(urls, speed, mix):
    images, files = [], []
    async with aiohttp.ClientSession() as session:
        for i, url in enumerate(urls):
            async with session.get(url) as response:
                response.raise_for_status()
                image = io.BytesIO(await response.read())
            if mix:
                images.append(image)
            else:
                files.append(await render(image, speed, f"pet_{i}.gif", pet_gif.make_pet_gif))
    if mix:
        return {"file": await render(images, speed, "petall.gif", multi_pet_gif.make_multi_pet_gif)}
    return {"files": files}


async def send_pets(ctx, args, *, mix=False):
    last = (args or "").rsplit(" ", 1)[-1]
    speed = max(20, int(last)) if last.isdecimal() else 40
    try:
        urls, label = targets_for(ctx, args, mix)
    except ValueError as exc:
        return await ctx.reply(str(exc))

    status = await ctx.reply("petting... 🫳")
    try:
        try:
            files = await make_files(urls, speed, mix)
        except Exception as exc:
            print(f"{'petmix' if mix else 'pet'} failed: {exc}")
            return await ctx.reply(
                "I couldn't pet those :( Make sure they're all images and try again." if mix
                else "I couldn't pet that :( Make sure it's an image and try again."
            )
        await ctx.reply(content=f"{ctx.author.mention} has pet {label} :3", **files)
    finally:
        await status.delete()
