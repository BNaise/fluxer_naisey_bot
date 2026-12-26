"""Load Naisey's own saved images and preserve animation when framing a draft."""
import base64
from io import BytesIO
from math import isfinite
import re

import aiohttp
from PIL import Image, ImageOps, ImageSequence

from funtions import profiles

MEDIA = "https://fluxerusercontent.com"


async def saved_image(bot, scope, field, expected_hash):
    if field not in ("avatar", "banner"):
        raise profiles.ProfileError("Choose an avatar or banner.")
    profile = await profiles.read_profile(bot, scope)
    asset = profile["values"][field]
    if (not isinstance(asset, str) or asset != expected_hash
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", asset)):
        raise profiles.ProfileError("The saved image changed. Reload the profile.")
    uid = profile["bot_id"]
    path = (f"/{field}s/{uid}" if scope == "global"
            else f"/guilds/{scope}/users/{uid}/{field}s")
    url = MEDIA + path + "/" + asset + (".gif" if asset.startswith("a_") else ".png")
    # Fixed CDN path, no arbitrary URLs, redirects or bot authorization headers.
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as http:
        async with http.get(url, allow_redirects=False) as response:
            if response.status != 200:
                raise profiles.ProfileError("Can't load the saved image. Upload the original to adjust it.")
            raw = bytearray()
            async for part in response.content.iter_chunked(65536):
                if len(raw) + len(part) > profiles.MAX_FILE:
                    raise profiles.ProfileError("Upload an original up to 10 MiB to adjust it.")
                raw.extend(part)
    try:
        with Image.open(BytesIO(raw), formats=["PNG", "JPEG", "GIF", "WEBP"]) as image:
            mime = Image.MIME[image.format]
            image.verify()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise profiles.ProfileError("Can't open this image. Upload the original to adjust it.") from None
    return {"image": f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")}


def crop_animation(field, data, frame):
    """The browser handles still images. Canvas alone would drop animated frames."""
    if (field not in ("avatar", "banner") or not isinstance(frame, list) or len(frame) != 4
            or not all(type(v) in (int, float) and -1000 <= v <= 1000 and isfinite(v) for v in frame)):
        raise profiles.ProfileError("Invalid image framing.")
    x, y, width, height = frame
    if width < 0.000001 or height < 0.000001:
        raise profiles.ProfileError("Invalid image framing.")
    profiles.check_image(data)
    raw = base64.b64decode(data.split(",", 1)[1])
    output = BytesIO()
    try:
        with Image.open(BytesIO(raw), formats=["GIF", "WEBP", "PNG"]) as source:
            # Bound both decoding work and the cropped frames held in memory.
            if source.width * source.height > 8000000:
                raise profiles.ProfileError("Use a smaller animation to adjust it.")
            size = (384, 384) if field == "avatar" else (672, 224)
            frames, durations = [], []
            for i, image in enumerate(ImageSequence.Iterator(source)):
                if i >= 150 or (i + 1) * image.width * image.height > 48000000:
                    raise profiles.ProfileError("Use a smaller or shorter animation to adjust it.")
                rgba = ImageOps.exif_transpose(image.convert("RGBA"))
                sx, sy = rgba.width / width, rgba.height / height
                matrix = (sx / size[0], 0, -x * sx, 0, sy / size[1], -y * sy)
                frames.append(rgba.transform(size, Image.Transform.AFFINE, matrix, Image.Resampling.BICUBIC))
                durations.append(int(image.info.get("duration", 100)))
            frames[0].save(output, "WEBP", save_all=True, append_images=frames[1:],
                           loop=source.info.get("loop", 0), duration=durations, quality=90, method=2)
    except (OSError, SyntaxError, ValueError, OverflowError, Image.DecompressionBombError):
        raise profiles.ProfileError("Can't crop this animation. Try a smaller file.") from None
    if output.tell() > profiles.MAX_FILE:
        raise profiles.ProfileError("The adjusted animation exceeds 10 MiB. Try a smaller file.")
    return {"image": "data:image/webp;base64," + base64.b64encode(output.getvalue()).decode("ascii")}
