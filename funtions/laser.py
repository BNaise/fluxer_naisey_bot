"""Render an avatar duel in memory, off the gateway's event loop."""
import asyncio
import io
import math
import random
from pathlib import Path

import aiohttp
import fluxer
from PIL import Image, ImageDraw, ImageOps, ImageSequence

EXPLOSION = Path(__file__).resolve().parents[1] / "files/images/gifs/laser_explosion.gif"
SIZE = (256, 112)
SOURCE = (47, 56)
TARGET = (197, 56)
MUZZLE = (83, 56)
MAX_BYTES = 8 * 1024 * 1024
_slots = asyncio.Semaphore(2)


async def fetch_avatar(session, user):
    url = user.avatar_url or user.default_avatar_url
    async with session.get(url, allow_redirects=False) as response:
        response.raise_for_status()
        data = io.BytesIO()
        async for chunk in response.content.iter_chunked(65536):
            if data.tell() + len(chunk) > MAX_BYTES:
                raise ValueError("Avatar too large")
            data.write(chunk)
        return data


def portrait(data):
    with Image.open(data) as image:
        if image.width * image.height > 4096 ** 2:
            raise ValueError("Avatar too large")
        face = ImageOps.fit(image.convert("RGBA"), (60, 60), Image.Resampling.LANCZOS)
    tile = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(tile)
    draw.ellipse((0, 0, 63, 63), "#29223c", outline="#ffffff", width=2)
    mask = Image.new("L", face.size)
    ImageDraw.Draw(mask).ellipse((0, 0, 59, 59), 255)
    tile.paste(Image.alpha_composite(Image.new("RGBA", face.size, "#29223c"), face), (2, 2), mask)
    return tile


def backdrop():
    frame = Image.new("RGB", SIZE, "#0c081b")
    draw = ImageDraw.Draw(frame)
    rng = random.Random(28)
    for _ in range(100):
        x, y = rng.randrange(256), rng.randrange(112)
        draw.point((x, y), rng.choice(("#71579a", "#372253", "#a793cf")))
    for x, y in [(9, 24), (89, 93), (153, 18), (235, 88)]:
        draw.line((x - 1, y, x + 1, y), "#79569d")
        draw.line((x, y - 2, x, y + 2), "#dcc7ff")
    return frame


def place(frame, sprite, center, dx=0):
    x, y = center
    frame.paste(sprite, (x + dx - sprite.width // 2, y - sprite.height // 2), sprite)


def charge(draw, t):
    x, y = MUZZLE
    for i in range(10):
        angle = math.tau * i / 10 + t
        distance = 42 * (1 - t) + 6
        dx, dy = math.cos(angle), math.sin(angle)
        draw.line((x + dx * distance, y + dy * distance,
                   x + dx * (distance + 5), y + dy * (distance + 5)), "#ff6284")
    radius = 1 + round(t ** 2 * 10)
    for color, scale in [("#b70943", 1), ("#ff344b", .75), ("#fff6c5", .48)]:
        r = round(radius * scale)
        draw.ellipse((x - r, y - r, x + r, y + r), color)


def beam(draw, end, width):
    x, y = MUZZLE
    for color, scale in [("#790633", 1), ("#ff124c", .7), ("#ff8884", .45), ("#fffbe2", .25)]:
        r = round(width * scale)
        draw.rectangle((x - 3, y - r, end, y + r), color)
        draw.ellipse((x - 3 - r, y - r, x - 3 + r, y + r), color)


def opening(background, source, target):
    for i in range(14):
        frame = background.copy()
        place(frame, target, TARGET)
        place(frame, source, SOURCE, -max(0, i - 10) * 2)
        draw = ImageDraw.Draw(frame)
        if 1 <= i <= 10:
            charge(draw, (i - 1) / 9)
        elif i > 10:
            beam(draw, min(TARGET[0], MUZZLE[0] + (i - 10) * 40), 8)
        yield frame, 350 if i == 0 else 50


def encode(frames):
    images, durations = [], []
    for frame, duration in frames:
        indexed = frame.quantize(colors=256, dither=Image.Dither.NONE)
        images.append(indexed.resize((512, 224), Image.Resampling.NEAREST))
        durations.append(duration)
    output = io.BytesIO()
    images[0].save(output, "GIF", save_all=True, append_images=images[1:],
                   duration=durations, loop=0, optimize=False, disposal=2)
    output.seek(0)
    return output


def animation(source, target, effect):
    background = backdrop()
    yield from opening(background, source, target)
    # The first spark is at (34, 55), below the centre of the smoke plume.
    # Anchor every frame to that point so the rising smoke stays in motion.
    scale = 1.5
    size = tuple(round(side * scale) for side in effect.size)
    origin = (TARGET[0] - round(34 * scale), TARGET[1] - round(55 * scale))
    for i, sprite in enumerate(ImageSequence.Iterator(effect)):
        burst = sprite.convert("RGBA").resize(size, Image.Resampling.NEAREST)
        frame = background.copy()
        place(frame, source, SOURCE, -max(0, 6 - i * 3))
        if i < 2:
            # Keep the target visible until the growing blast covers it.
            hit = target if i == 0 else target.resize((42, 42), Image.Resampling.NEAREST)
            place(frame, hit, TARGET)
            beam(ImageDraw.Draw(frame), TARGET[0], 9 if i == 0 else 3)
        frame.paste(burst, origin, burst)
        yield frame, sprite.info.get("duration") or 100
    frame = background.copy()
    place(frame, source, SOURCE)
    yield frame, 280


def make_laser(source, target):
    with Image.open(EXPLOSION) as effect:
        return encode(animation(portrait(source), portrait(target), effect))


async def send_laser(ctx):
    if len(ctx.mentions) != 1:
        return await ctx.reply("Mention one person to laser :3")
    if not EXPLOSION.is_file():
        return await ctx.reply("The laser explosion animation is missing.")
    if _slots.locked():
        return await ctx.reply("Lasers are recharging! Try again in a moment.")
    async with _slots:
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
                source, target = await asyncio.gather(
                    fetch_avatar(session, ctx.author), fetch_avatar(session, ctx.mentions[0])
                )
            gif = await asyncio.to_thread(make_laser, source, target)
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError, ValueError, Image.DecompressionBombError):
            return await ctx.reply("I couldn't make the laser GIF. Try again in a moment.")
        await ctx.reply(file=fluxer.File(gif, filename="laser.gif"))
