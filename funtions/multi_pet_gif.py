import math

from PIL import Image

from funtions.pet_gif import pet_frames, save_frames


def make_multi_pet_gif(avatar_byte_list, dest, speed_ms=20):
    individual_frames = [
        [frame.convert("RGBA") for frame in pet_frames(avatar)]
        for avatar in avatar_byte_list
    ]
    frame_count = min(len(f) for f in individual_frames)

    cols = 3
    rows = math.ceil(len(individual_frames) / cols)

    cell_width = max(f[0].width for f in individual_frames)
    cell_height = max(f[0].height for f in individual_frames)

    canvas_width = cols * cell_width
    canvas_height = rows * cell_height

    combined_frames = []
    for i in range(frame_count):
        canvas = Image.new("RGBA", (canvas_width, canvas_height), (0, 0, 0, 0))

        for user_index, frames in enumerate(individual_frames):
            frame = frames[i]
            row = user_index // cols
            col = user_index % cols

            x = col * cell_width
            y = row * cell_height
            canvas.paste(frame, (x, y), frame)

        combined_frames.append(canvas)

    save_frames(combined_frames, dest, speed_ms)
