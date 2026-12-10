"""Record a real terminal session for the mkifs-lint live demo.

The session is a real pty: every byte in the recording is what a real bash,
real git and real mkifs-lint process printed on this machine, in real time.
This script only types the commands and stores the stream with timestamps.

    python3 work/mkifs-lint-live/capture.py
"""

from __future__ import annotations

import fcntl
import json
import os
import pty
import random
import select
import shutil
import struct
import sys
import termios
import time
from pathlib import Path

ROWS, COLS = 27, 118
HERE = Path(__file__).resolve().parent
EVENTS = HERE / "session.json"
HOME = Path("/tmp/hansang")
DEMO = HOME / "demo"

PROMPT = r"hansang@qnx-x86-host:\w$ "
CAP_OPEN = "A real terminal on a Linux host. The public repository is cloned from GitHub, live."
CAP_BROKEN = "Six mistakes, each reported at its line with the fix to write instead."
CAP_CLEAN = "The same check on a real QEMU x86_64 image: no findings, and the layout mkifs will produce."
CAP_STRICT = "Warnings can fail CI too: --strict exits 3."
CAP_TESTS = "37 unit tests: parser, every diagnostic code, exit codes. Run live."
STEPS = [
    ("python3 --version", 2.0, CAP_OPEN),
    ("uname -srm", 2.0, None),
    ("git clone --depth 1 https://github.com/gongback-lab/mkifs-lint.git", 1.4, None),
    ("cd mkifs-lint", 1.2, None),
    ("ls", 1.6, None),
    ("wc -l mkifs_lint/*.py", 3.0, None),
    ("python3 -m mkifs_lint --version", 2.0, None),
    ("clear", 0.8, None),
    ("cat -n examples/broken.build", 4.0, CAP_BROKEN),
    ("python3 -m mkifs_lint examples/broken.build; echo \"exit code: $?\"", 5.0, None),
    ("clear", 0.8, None),
    ("python3 -m mkifs_lint images/qemu-x86_64.build", 5.0, CAP_CLEAN),
    ("clear", 0.8, None),
    ("python3 -m mkifs_lint tests/fixtures/warning-only.build --strict", 3.0, CAP_STRICT),
    ("echo \"exit code: $?\"", 2.5, None),
    ("clear", 0.8, None),
    ("python3 -m unittest discover -s tests -v", 5.0, CAP_TESTS),
]


def set_size(fd: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLS, 0, 0))


def main() -> None:
    if DEMO.exists():
        shutil.rmtree(DEMO)
    DEMO.mkdir(parents=True)

    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(HOME),
        "TERM": "xterm-256color",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PS1": PROMPT,
        "PS2": "> ",
        "PWD": str(DEMO),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
    }

    pid, master = pty.fork()
    if pid == 0:  # child
        os.chdir(DEMO)
        os.execvpe("/bin/bash", ["/bin/bash", "--noprofile", "--norc", "-i"], env)

    set_size(master)
    os.set_blocking(master, False)

    events: list[dict] = []
    marks: list[dict] = []
    start = time.monotonic()

    def emit(chunk: bytes) -> None:
        if chunk:
            events.append({"t": round(time.monotonic() - start, 4), "s": chunk.decode("utf-8", "replace")})

    def pump(until: float) -> None:
        while True:
            left = until - time.monotonic()
            if left <= 0:
                return
            ready, _, _ = select.select([master], [], [], min(left, 0.05))
            if not ready:
                continue
            try:
                emit(os.read(master, 65536))
            except OSError:
                return

    def idle(quiet: float = 0.9, minimum: float = 1.0, limit: float = 90.0) -> None:
        last = time.monotonic()
        began = time.monotonic()
        while time.monotonic() - began < limit:
            ready, _, _ = select.select([master], [], [], 0.05)
            if ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    return
                if chunk:
                    emit(chunk)
                    last = time.monotonic()
                    continue
            if time.monotonic() - last >= quiet and time.monotonic() - began >= minimum:
                return

    pump(time.monotonic() + 1.0)
    rng = random.Random(20261211)

    for index, (command, hold, caption) in enumerate(STEPS):
        if caption:
            marks.append({"t": round(time.monotonic() - start, 4), "caption": caption})
            events.append({"t": round(time.monotonic() - start, 4), "s": "", "mark": index})
        for char in command:
            os.write(master, char.encode())
            pump(time.monotonic() + rng.uniform(0.035, 0.08))
        pump(time.monotonic() + rng.uniform(0.15, 0.28))
        os.write(master, b"\r")
        idle(quiet=0.9, minimum=1.0, limit=90.0)
        pump(time.monotonic() + hold)

    pump(0.8)
    marks.append({"t": round(time.monotonic() - start, 4), "caption": None})
    os.write(master, b"exit\r")
    pump(time.monotonic() + 0.8)

    EVENTS.write_text(json.dumps({"rows": ROWS, "cols": COLS, "prompt": PROMPT, "marks": marks,
                                  "events": events}, ensure_ascii=False), encoding="utf-8")
    total = events[-1]["t"] if events else 0
    print(f"events={len(events)} duration={total:.1f}s")
    for mark in marks:
        print(f"  {mark['t']:6.1f}s  {mark['caption']}")
    with (HERE / "session.txt").open("w", encoding="utf-8") as handle:
        handle.write("".join(item["s"] for item in events))


if __name__ == "__main__":
    main()
