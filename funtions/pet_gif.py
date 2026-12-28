"""Frame generation and encoding shared by pet and petmix."""
import io
from itertools import chain

from petpetgif_fix import petpet, saveGif
from PIL import Image, ImageSequence


class PaletteChain:
    @staticmethod
    def from_iterable(colors):
        return bytes(chain.from_iterable(colors))


# The GIF encoder expects packed palette bytes.
saveGif.chain = PaletteChain
MIN_SPEED_MS = 20


def pet_frames(source):
    temp = io.BytesIO()
    petpet.make(source, temp)
    temp.seek(0)
    with Image.open(temp) as image:
        return [frame.copy() for frame in ImageSequence.Iterator(image)]


def save_frames(frames, dest, speed_ms):
    frames[0].save(
        dest, format="GIF", save_all=True, append_images=frames[1:],
        duration=speed_ms, loop=0, disposal=2,
    )


def make_pet_gif(source, dest, speed_ms=20):
    save_frames(pet_frames(source), dest, max(speed_ms, MIN_SPEED_MS))
