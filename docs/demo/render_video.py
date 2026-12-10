"""Render the recorded mkifs-lint session (session.json) into a 1080p video.

Every character comes from the real pty stream captured by capture.py; this
script only draws that stream as a terminal window at real time, with the
captions typed next to it. Nothing here is a slide: the text is the output the
tool printed.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
SESSION = HERE / "session.json"
OUT = HERE / "terminal.mp4"

W, H = 1920, 1080
FPS = 20
BG = (13, 17, 23)
BAR = (22, 27, 34)
TEXT = (201, 209, 217)
MUTED = (139, 148, 158)
FAINT = (88, 96, 105)
GREEN = (126, 231, 135)
RED = (255, 123, 114)
AMBER = (227, 179, 65)
BLUE = (121, 192, 255)
WHITE = (230, 237, 243)

FS = 24
LH = 32
CW = 14.0
TOP = 96
LEFT = 134
ROWS, COLS = 27, 118
CAP_Y = 968

MONO = "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"
MONO_B = "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf"
SANS = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
SANS_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

PROMPT_RE = re.compile(r"^(hansang@qnx-x86-host:[^$]*\$ )")


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


F_MONO = font(MONO, FS)
F_MONO_B = font(MONO_B, FS)
F_UI = font(SANS, 24)
F_UI_B = font(SANS_B, 24)
F_CAP = font(SANS, 27)
F_CAP_B = font(SANS_B, 27)


class Term:
    def __init__(self, rows: int, cols: int) -> None:
        self.rows = rows
        self.cols = cols
        self.grid = [[" "] * cols for _ in range(rows)]
        self.r = 0
        self.c = 0

    def _newline(self) -> None:
        self.c = 0
        self.r += 1
        if self.r >= self.rows:
            self.grid.pop(0)
            self.grid.append([" "] * self.cols)
            self.r = self.rows - 1

    def _put(self, ch: str) -> None:
        if self.c >= self.cols:
            self._newline()
        self.grid[self.r][self.c] = ch
        self.c += 1

    def clear(self) -> None:
        self.grid = [[" "] * self.cols for _ in range(self.rows)]
        self.r = self.c = 0

    def feed(self, text: str) -> None:
        i = 0
        n = len(text)
        while i < n:
            ch = text[i]
            if ch == "\x1b":
                m = re.match(r"\x1b\[([?0-9;]*)([A-Za-z])", text[i:])
                if m:
                    params, final = m.group(1), m.group(2)
                    if final == "K":
                        for x in range(self.c, self.cols):
                            self.grid[self.r][x] = " "
                    elif final == "J":
                        if params in ("2", "3", ""):
                            self.clear()
                    elif final == "H":
                        self.r = self.c = 0
                    elif final == "A":
                        self.r = max(0, self.r - 1)
                    elif final == "B":
                        self.r = min(self.rows - 1, self.r + 1)
                    elif final == "C":
                        self.c = min(self.cols - 1, self.c + 1)
                    elif final == "D":
                        self.c = max(0, self.c - 1)
                    i += m.end()
                    continue
                i += 1
                continue
            if ch == "\r":
                self.c = 0
            elif ch == "\n":
                self._newline()
            elif ch == "\b":
                self.c = max(0, self.c - 1)
            elif ch == "\t":
                stop = (self.c // 8 + 1) * 8
                while self.c < min(stop, self.cols):
                    self._put(" ")
            elif ch == "\x07":
                pass
            else:
                self._put(ch)
            i += 1

    def lines(self) -> list[str]:
        return ["".join(row).rstrip() for row in self.grid]

    def cursor(self) -> tuple[int, int]:
        return self.r, self.c


def spans(row: str) -> list[tuple[int, int, tuple[int, int, int]]]:
    """Colour spans over one row, decided from what the line is."""
    text = row.rstrip()
    out: list[tuple[int, int, tuple[int, int, int]]] = []
    if not text:
        return out

    prompt = PROMPT_RE.match(text)
    start = 0
    if prompt:
        out.append((0, prompt.end(), GREEN))
        start = prompt.end()

    body = text[start:]
    stripped = body.strip()
    offset = start + (len(body) - len(body.lstrip()))

    def whole(color) -> None:
        out.append((offset, len(text), color))

    if stripped in ("ERROR",):
        whole(RED)
    elif stripped in ("WARNING",):
        whole(AMBER)
    elif stripped in ("NOTE",):
        whole(BLUE)
    elif stripped.startswith("hint:"):
        whole(MUTED)
    elif stripped.startswith("SUMMARY:"):
        zero_err = "0 error(s)" in stripped
        zero_warn = "0 warning(s)" in stripped
        whole(GREEN if (zero_err and zero_warn) else (AMBER if zero_err else RED))
    elif stripped == "IMAGE LAYOUT":
        whole(BLUE)
    elif re.match(r"^mkifs-lint 0\.1\.0\s{2}\S", stripped):
        out.append((offset, offset + len("mkifs-lint 0.1.0"), GREEN))
    elif stripped.startswith("Ran ") and "tests in" in stripped:
        whole(WHITE)
    elif stripped == "OK":
        whole(GREEN)
    elif "exit code:" in stripped:
        tail = stripped.split("exit code:")[-1].strip()
        color = GREEN if tail == "0" else (AMBER if tail == "3" else RED)
        out.append((text.rfind("exit code:"), len(text), color))
    elif stripped.endswith("... ok"):
        out.append((len(text) - 2, len(text), GREEN))
    elif stripped.startswith("python3 -m") or stripped.startswith("git ") or stripped.startswith("uname"):
        out.append((start, len(text), WHITE))
    elif stripped.endswith("DONE") or stripped.endswith(", done."):
        pass

    out.sort()
    return out


def draw_row(draw: ImageDraw.ImageDraw, row: str, y: int) -> None:
    if not row:
        return
    marks = spans(row)
    if not marks:
        draw.text((LEFT, y), row, font=F_MONO, fill=TEXT)
        return
    # Paint default text first, then the coloured spans on top of it.
    draw.text((LEFT, y), row, font=F_MONO, fill=TEXT)
    for begin, end, color in marks:
        piece = row[begin:end]
        if not piece.strip():
            continue
        draw.text((LEFT + begin * CW, y), piece, font=F_MONO, fill=color)


def record_badge(draw: ImageDraw.ImageDraw, seconds: float) -> None:
    stamp = f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}"
    draw.ellipse((1700, 26, 1712, 38), fill=(255, 110, 110))
    draw.text((1722, 20), f"REC  {stamp}", font=F_UI_B, fill=(200, 120, 120))


def frame_header(draw: ImageDraw.ImageDraw, cwd: str) -> None:
    draw.rectangle((0, 0, W, 60), fill=BAR)
    title = "hansang@qnx-x86-host : bash"
    draw.text((LEFT, 17), title, font=F_UI_B, fill=(180, 188, 198))
    x = LEFT + draw.textlength(title, font=F_UI_B) + 28
    draw.text((x, 19), f"\u2014 {cwd}", font=F_UI, fill=FAINT)
    draw.line((0, 60, W, 60), fill=(38, 44, 52), width=1)


def frame_caption(draw: ImageDraw.ImageDraw, caption: str, progress: float) -> None:
    draw.rectangle((0, CAP_Y, W, H), fill=(15, 20, 27))
    draw.line((0, CAP_Y, W, CAP_Y), fill=(38, 44, 52), width=1)
    if caption:
        draw.text((LEFT, CAP_Y + 28), caption, font=F_CAP, fill=(214, 221, 230))
    draw.rectangle((0, H - 4, W, H), fill=(35, 41, 49))
    draw.rectangle((0, H - 4, int(W * progress), H), fill=GREEN)


def main() -> None:
    data = json.loads(SESSION.read_text(encoding="utf-8"))
    marks = [m for m in data["marks"] if m["caption"]]
    term = Term(data["rows"], data["cols"])

    events = sorted(data["events"], key=lambda item: item["t"])
    stream: list[tuple[float, str]] = [(item["t"], item["s"]) for item in events if item["s"]]
    duration = max(item["t"] for item in events) + 0.6

    total = int(duration * FPS)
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

    pointer = 0
    caption = marks[0]["caption"] if marks else ""
    mark_index = 0
    last_cwd = "~/demo"

    for index in range(total):
        now = index / FPS
        while pointer < len(stream) and stream[pointer][0] <= now:
            term.feed(stream[pointer][1])
            pointer += 1
        while mark_index + 1 < len(marks) and marks[mark_index + 1]["t"] <= now:
            mark_index += 1
            caption = marks[mark_index]["caption"]

        image = Image.new("RGB", (W, H), BG)
        draw = ImageDraw.Draw(image)
        frame_header(draw, last_cwd)
        record_badge(draw, now)

        for row_index, row in enumerate(term.lines()):
            if row:
                draw_row(draw, row, TOP + row_index * LH)

        cur_r, cur_c = term.cursor()
        if cur_r < ROWS and (now % 1.0) < 0.62:
            cy = TOP + cur_r * LH + 4
            draw.rectangle((LEFT + cur_c * CW, cy, LEFT + cur_c * CW + CW - 2, cy + 20),
                           fill=(126, 231, 135))

        # The prompt line shows the directory the real shell is in.
        for row in reversed(term.lines()):
            match = PROMPT_RE.match(row)
            if match:
                last_cwd = match.group(1).split(":")[1].rstrip("$ ").strip()
                break

        frame_caption(draw, caption, min(1.0, now / duration))
        encoder.stdin.write(image.tobytes())

    encoder.stdin.close()
    encoder.wait()
    print(f"wrote {OUT} {duration:.1f}s {total} frames")


if __name__ == "__main__":
    main()
