"""Build the mkifs-lint demo video (docs/mkifs-lint-demo.mp4).

Every terminal scene runs the real command in this repository and shows the
text it printed. The video never claims a run against mkifs.

Run:  python3 docs/make_video.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "mkifs-lint-demo.mp4"
FRAMES = ROOT / "docs" / "video-frames"

W, H = 1920, 1080
BG = (13, 15, 19)
CARD = (21, 24, 30)
TEXT = (226, 229, 235)
MUTED = (140, 147, 160)
ACCENT = (94, 208, 173)
RED = (255, 118, 118)
WARN = (255, 176, 84)
BLUE = (110, 176, 255)

F_SANS = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
F_SANS_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
F_MONO = "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"
F_MONO_B = "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def base() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(image)
    draw.text((80, 52), "MKIFS-LINT", font=font(F_SANS_B, 20), fill=ACCENT)
    draw.text((W - 80 - 300, 54), "QNX Global Hackathon 2026", font=font(F_SANS, 18), fill=MUTED)
    return image, draw


def progress(draw: ImageDraw.ImageDraw, value: float) -> None:
    draw.line((80, H - 46, W - 80, H - 46), fill=(38, 42, 50), width=3)
    draw.line((80, H - 46, 80 + (W - 160) * value, H - 46), fill=ACCENT, width=3)


def save(image: Image.Image, name: str) -> Path:
    path = FRAMES / name
    image.save(path)
    return path


def title_scene() -> Path:
    image, draw = base()
    draw.text((80, 300), "mkifs-lint", font=font(F_SANS_B, 104), fill=TEXT)
    draw.text((84, 440), "Find the QNX image buildfile mistake before mkifs does", font=font(F_SANS, 40), fill=ACCENT)
    for index, line in enumerate([
        "The grammar is parsed, not grepped.",
        "Every error says what to write instead.",
        "The image layout is printed before the build.",
    ]):
        draw.text((84, 570 + index * 46), line, font=font(F_SANS, 28), fill=MUTED)
    draw.text((84, 810), "Developer Tooling & Host Tools  ·  Lee Hansang", font=font(F_SANS, 24), fill=(96, 104, 118))
    progress(draw, 0.03)
    return save(image, "01-title.png")


def problem_scene() -> Path:
    image, draw = base()
    draw.text((80, 130), "A buildfile that looks reasonable", font=font(F_SANS_B, 52), fill=TEXT)
    draw.text((80, 196), "mkifs reads it line by line, and its error messages do not explain the rule.", font=font(F_SANS, 26), fill=MUTED)

    draw.rounded_rectangle((80, 270, 1180, 720), radius=10, fill=CARD)
    lines = [
        ("[search=.:${QNX_TARGET}/x86_64/lib]", None),
        ("", None),
        ("[+script] .script = {", None),
        ('    display_msg "starting"', None),
        ("}", None),
        ("", None),
        ("[uid=0] [gid=0] /proc/boot/app", RED),
        ("[perms = 0755] /proc/boot/tool", RED),
        ("[type=link] /bin/cat=/proc/boot/cat", WARN),
    ]
    for index, (line, color) in enumerate(lines):
        draw.text((110, 300 + index * 44), line, font=font(F_MONO, 24), fill=color or TEXT)

    draw.text((1240, 320), "mkifs", font=font(F_SANS_B, 34), fill=TEXT)
    draw.text((1240, 380), "rejects line 7:", font=font(F_SANS, 26), fill=RED)
    draw.text((1260, 420), "one bracket pair only", font=font(F_SANS, 24), fill=MUTED)
    draw.text((1240, 480), "rejects line 8:", font=font(F_SANS, 26), fill=RED)
    draw.text((1260, 520), "no spaces around =", font=font(F_SANS, 24), fill=MUTED)
    draw.text((1240, 580), "accepts line 9,", font=font(F_SANS, 26), fill=WARN)
    draw.text((1260, 620), "then fails at boot", font=font(F_SANS, 24), fill=MUTED)
    progress(draw, 0.12)
    return save(image, "02-problem.png")


def terminal(name: str, title: str, caption: str, lines: list[str], value: float, accent=ACCENT,
             colors: dict[int, tuple] | None = None) -> Path:
    image, draw = base()
    draw.text((80, 120), title, font=font(F_SANS_B, 44), fill=TEXT)
    draw.rounded_rectangle((80, 205, 1840, 860), radius=12, fill=CARD)
    draw.rounded_rectangle((80, 205, 1840, 252), radius=12, fill=(30, 34, 42))
    for index, color in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        draw.ellipse((104 + index * 26, 220, 118 + index * 26, 234), fill=color)
    draw.text((196, 216), "terminal", font=font(F_MONO, 19), fill=MUTED)

    y = 292
    for index, line in enumerate(lines):
        if not line:
            y += 14
            continue
        color = TEXT
        if line.startswith("$"):
            color = ACCENT
        if colors and index in colors:
            color = colors[index]
        draw.text((118, y), line, font=font(F_MONO, 22), fill=color)
        y += 29
    draw.text((80, 900), caption, font=font(F_SANS, 27), fill=accent)
    progress(draw, value)
    return save(image, name)


def run(*args: str) -> list[str]:
    result = subprocess.run([sys.executable, "-m", "mkifs_lint", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return result.stdout.rstrip().splitlines()


def broken_lines() -> list[str]:
    lines = run("examples/broken.build")
    # Keep the header, the errors and the summary; the abridgement is marked.
    out = [lines[0], lines[1], lines[2], ""]
    errors = [line for line in lines[4:] if line.startswith("ERROR") or line.startswith("  ") or line.startswith("WARNING")]
    kept = errors[:11]
    out.extend(kept)
    out.append("  ...")
    out.append(next(line for line in lines if line.startswith("SUMMARY")))
    return out


def clean_lines() -> list[str]:
    lines = run("images/qemu-x86_64.build")
    return [lines[0], lines[1], lines[2], ""] + lines[4:16]


def test_lines() -> list[str]:
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    tail = [line for line in result.stderr.rstrip().splitlines() if line.strip()][-4:]
    return ["$ python3 -m unittest discover -s tests", ""] + tail


def idea_scene() -> Path:
    image, draw = base()
    draw.text((80, 140), "The check mkifs does not do", font=font(F_SANS_B, 56), fill=TEXT)
    draw.text((80, 214), "A link to a file that nothing puts in the image builds, and fails on the device.", font=font(F_SANS, 26), fill=MUTED)

    draw.rounded_rectangle((80, 300, 1840, 560), radius=12, fill=CARD)
    draw.text((120, 340), "[type=link] /bin/cat=/proc/boot/cat", font=font(F_MONO, 26), fill=TEXT)
    draw.text((120, 400), "  link    /bin/cat   points at '/proc/boot/cat', which this buildfile never places in the image",
              font=font(F_MONO, 22), fill=WARN)
    draw.text((120, 460), "  hint: add the file to the buildfile, or confirm that another image provides it",
              font=font(F_MONO, 22), fill=MUTED)

    draw.text((80, 640), "The tool resolves every entry to its real image path,", font=font(F_SANS, 30), fill=TEXT)
    draw.text((80, 690), "because a bare name lands under the current prefix, not at the root.", font=font(F_SANS, 30), fill=TEXT)
    draw.text((80, 770), "ksh  +  [type=link] /bin/sh=/proc/boot/ksh   ->   satisfied", font=font(F_MONO, 26), fill=ACCENT)
    progress(draw, 0.9)
    return save(image, "06-idea.png")


def status_scene() -> Path:
    image, draw = base()
    draw.text((80, 150), "What is verified, and what is not", font=font(F_SANS_B, 54), fill=TEXT)
    left = [
        ("Verified", ACCENT),
        ("37 unit tests pass", None),
        ("Parser follows the mkifs grammar", None),
        ("Every error code has a test", None),
        ("Clean image file: 0 findings", None),
    ]
    right = [
        ("Not verified", WARN),
        ("No mkifs binary in this build", None),
        ("No QNX SDP installed here", None),
        ("Search paths are not resolved on disk", None),
        ("The checks follow the published grammar", None),
    ]
    for column, items in enumerate([left, right]):
        x = 90 + column * 880
        draw.text((x, 280), items[0][0], font=font(F_SANS_B, 34), fill=items[0][1])
        for index, (line, _) in enumerate(items[1:]):
            draw.text((x, 350 + index * 60), "·", font=font(F_SANS_B, 30), fill=MUTED)
            draw.text((x + 34, 352 + index * 60), line, font=font(F_SANS, 26), fill=TEXT)
    draw.text((90, 700), "Next step with an SDP: run it beside mkifs on the same buildfiles and compare.", font=font(F_SANS, 26), fill=MUTED)
    progress(draw, 0.96)
    return save(image, "08-status.png")


def end_scene() -> Path:
    image, draw = base()
    draw.text((80, 350), "mkifs-lint", font=font(F_SANS_B, 96), fill=TEXT)
    draw.text((84, 480), "The buildfile check that runs in a second, not a build.", font=font(F_SANS, 36), fill=ACCENT)
    draw.text((84, 600), "github.com/gongback-lab/mkifs-lint", font=font(F_MONO, 28), fill=MUTED)
    draw.text((84, 650), "Python 3.9+  ·  no dependencies  ·  MIT", font=font(F_MONO, 26), fill=MUTED)
    draw.text((84, 740), "Built by Lee Hansang", font=font(F_SANS_B, 30), fill=TEXT)
    progress(draw, 1.0)
    return save(image, "09-end.png")


def main() -> None:
    FRAMES.mkdir(parents=True, exist_ok=True)
    for old in FRAMES.glob("*.png"):
        old.unlink()

    scenes: list[tuple[Path, int]] = [
        (title_scene(), 8),
        (problem_scene(), 16),
        (terminal(
            "03-broken.png",
            "Run it on the broken buildfile",
            "Six errors and three warnings, each on the line that caused it. Output abridged.",
            ["$ python3 -m mkifs_lint examples/broken.build"] + broken_lines(),
            0.42,
            colors={5: RED, 6: RED, 7: RED, 8: RED, 9: RED, 10: RED},
        ), 20),
        (idea_scene(), 18),
        (terminal(
            "05-clean.png",
            "The same check on a real image",
            "A QEMU x86_64 image: no findings, and the layout mkifs will produce.",
            ["$ python3 -m mkifs_lint images/qemu-x86_64.build"] + clean_lines(),
            0.72,
        ), 20),
        (terminal(
            "07-tests.png",
            "The rules are tested",
            "Parser, every error code, the prefix resolution, and the exit codes.",
            test_lines(),
            0.84,
        ), 10),
        (status_scene(), 14),
        (end_scene(), 9),
    ]

    concat = FRAMES / "concat.txt"
    with concat.open("w", encoding="utf-8") as handle:
        for path, seconds in scenes:
            handle.write(f"file '{path.name}'\n")
            handle.write(f"duration {seconds}\n")
        handle.write(f"file '{scenes[-1][0].name}'\n")

    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", str(concat),
        "-vf", "scale=1280:720,fps=25,format=yuv420p",
        "-threads", "2", "-filter_threads", "1",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-movflags", "+faststart",
        str(OUT),
    ], check=True, cwd=FRAMES)

    print(f"wrote {OUT.relative_to(ROOT)}  ({sum(s for _, s in scenes)} s)")


if __name__ == "__main__":
    main()
