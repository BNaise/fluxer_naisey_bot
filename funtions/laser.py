"""Render an avatar duel in memory, off the gateway's event loop."""
import asyncio
import io
from pathlib import Path

import aiohttp
import fluxer
from PIL import Image, ImageDraw, ImageOps, ImageSequence

IMAGES = Path(__file__).resolve().parents[1] / "files/images"
BACKGROUND = IMAGES / "laser_background.png"
BEAM = IMAGES / "gifs/laser_beam.gif"
EXPLOSION = IMAGES / "gifs/laser_explosion.gif"
SIZE = (256, 112)
SOURCE = (47, 56)
TARGET = (197, 56)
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


def place(frame, sprite, center, dx=0):
    x, y = center
    frame.paste(sprite, (x + dx - sprite.width // 2, y - sprite.height // 2), sprite)


def overlay(frame, sprite):
    layer = sprite.convert("RGBA").resize(SIZE, Image.Resampling.NEAREST)
    frame.paste(layer, (0, 0), layer)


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


def animation(source, target, background, beam, effect):
    # The final two beam frames overlap the first two explosion frames.
    # Short replacements can also be a still or a two-frame animation.
    overlap = 2 if beam.n_frames >= 3 else 0
    impact = beam.n_frames - overlap
    for i in range(impact):
        beam.seek(i)
        frame = background.copy()
        place(frame, target, TARGET)
        recoil = max(0, i - max(0, impact - 4)) * 2
        place(frame, source, SOURCE, -recoil)
        overlay(frame, beam)
        yield frame, beam.info.get("duration") or 50


    # The first spark is at (34, 55), below the centre of the smoke plume.
    # Anchor every frame to that point so the rising smoke stays in motion.
    scale = 1.5
    size = tuple(round(side * scale) for side in effect.size)
    origin = (TARGET[0] - round(34 * scale), TARGET[1] - round(55 * scale))
    for i, sprite in enumerate(ImageSequence.Iterator(effect)):
        burst = sprite.convert("RGBA").resize(size, Image.Resampling.NEAREST)
        frame = background.copy()
        place(frame, source, SOURCE, -max(0, 6 - i * 3))
        duration = sprite.info.get("duration") or 100
        if i < 2:
            # Keep the target visible until the growing blast covers it.
            hit = target if i == 0 else target.resize((42, 42), Image.Resampling.NEAREST)
            place(frame, hit, TARGET)
        if i < overlap:
            beam.seek(impact + i)
            overlay(frame, beam)
            duration = beam.info.get("duration") or duration
        frame.paste(burst, origin, burst)
        yield frame, duration
    frame = background.copy()
    place(frame, source, SOURCE)
    yield frame, 280


def make_laser(source, target):
    with Image.open(BACKGROUND) as image:
        background = image.convert("RGB").resize(SIZE, Image.Resampling.NEAREST)
    with Image.open(BEAM) as beam, Image.open(EXPLOSION) as effect:
        return encode(animation(portrait(source), portrait(target), background, beam, effect))


async def send_laser(ctx):
    if len(ctx.mentions) != 1:
        return await ctx.reply("Mention one person to laser :3")
    for asset in (BACKGROUND, BEAM, EXPLOSION):
        if not asset.is_file():
            return await ctx.reply(f"Missing laser artwork: {asset.name}")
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
        await ctx.reply(
            content=f"{ctx.mentions[0].mention} got lasered by {ctx.author.mention}",
            file=fluxer.File(gif, filename="laser.gif"),
        )
