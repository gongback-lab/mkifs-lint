"""Assemble the GitHub page section and join it to the terminal recording."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
GH = HERE / "frames"
OUT = HERE / "github.mp4"
FINAL = HERE / "mkifs-lint-live-demo.mp4"

W, H = 1920, 1080
FPS = 20
AREA_H = 968
SHOT = 3.2
FADE = 0.6
CAPTION = "The public repository, github.com/gongback-lab/mkifs-lint: the README, the checks and the tests."

F_SANS = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
F_SANS_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
GREEN = (126, 231, 135)


FRAME_W = 1720
FRAME_H = 880


def fit(path: Path) -> Image.Image:
    """Letterbox the real screenshot into the dark canvas the terminal used."""
    shot = Image.open(path).convert("RGB")
    scale = min(FRAME_W / shot.width, FRAME_H / shot.height)
    shot = shot.resize((int(shot.width * scale + 0.5), int(shot.height * scale + 0.5)), Image.LANCZOS)
    canvas = Image.new("RGB", (W, AREA_H), (13, 17, 23))
    x = (W - shot.width) // 2
    y = (AREA_H - shot.height) // 2
    canvas.paste(shot, (x, y))
    return canvas


def main() -> None:
    shots = [fit(path) for path in sorted(GH.glob("*.png"))]
    caption_font = ImageFont.truetype(F_SANS, 27)
    head_font = ImageFont.truetype(F_SANS_B, 24)
    head_small = ImageFont.truetype(F_SANS, 24)

    # Timeline: each shot holds SHOT seconds, FADE seconds of crossfade between.
    spans: list[tuple[int, int, int, int]] = []  # shot index, from frame, to frame
    cursor = 0
    for index in range(len(shots)):
        length = int(SHOT * FPS)
        spans.append((index, cursor, cursor + length))
        cursor += length - int(FADE * FPS)
    total = spans[-1][2]

    encoder = subprocess.Popen(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(OUT),
        ],
        stdin=subprocess.PIPE,
    )
    assert encoder.stdin is not None

    fade_frames = int(FADE * FPS)
    for frame in range(total):
        current = [span for span in spans if span[1] <= frame < span[2]][-1]
        index, begin, _ = current
        canvas = shots[index].copy()
        # Crossfade into the next shot over the last fade_frames of this span.
        since = current[2] - 1 - frame
        nxt = index + 1
        if nxt < len(shots) and since < fade_frames:
            alpha = 1.0 - (since + 1) / fade_frames
            canvas = Image.blend(canvas, shots[nxt], alpha)

        image = Image.new("RGB", (W, H), (13, 17, 23))
        image.paste(canvas, (0, 0))
        draw = ImageDraw.Draw(image)

        draw.rectangle((0, AREA_H, W, H), fill=(15, 20, 27))
        draw.line((0, AREA_H, W, AREA_H), fill=(38, 44, 52), width=1)
        draw.text((134, AREA_H + 28), CAPTION, font=caption_font, fill=(214, 221, 230))
        draw.rectangle((0, H - 4, W, H), fill=(35, 41, 49))
        draw.rectangle((0, H - 4, int(W * (frame + 1) / total), H), fill=GREEN)

        encoder.stdin.write(image.tobytes())

    encoder.stdin.close()
    encoder.wait()
    print(f"wrote {OUT} {total / FPS:.1f}s")

    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(HERE / "terminal.mp4"), "-i", str(OUT),
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[out]",
            "-map", "[out]", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart", str(FINAL),
        ],
        check=True,
    )
    print(f"wrote {FINAL}")


if __name__ == "__main__":
    main()
