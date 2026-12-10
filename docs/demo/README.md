# How the demo video was made

`docs/mkifs-lint-demo.mp4` (1:31) is a screen recording, not a slide deck. It was made from three
pieces, all in this folder:

| file | what it does |
| --- | --- |
| `capture_session.py` | runs bash in a real pty, types the commands, and stores every byte the real `git`, `python3` and `mkifs_lint` processes printed, with timestamps (`session.json`) |
| `render_video.py` | draws that byte stream as a 1080p terminal at real time, 20 fps (`terminal.mp4`) |
| `build_video.py` | joins it to browser screenshots of this repository page (`frames/`) and writes `mkifs-lint-demo.mp4` |

```console
$ python3 docs/demo/capture_session.py     # ~90 s of real execution
$ python3 docs/demo/render_video.py
$ python3 docs/demo/build_video.py
```

The terminal section contains no image, caption or text that a process did not print: the clone
from GitHub, the diagnostics for `examples/broken.build`, the clean run over
`images/qemu-x86_64.build`, the `--strict` exit code, and the output of
`python3 -m unittest discover -s tests -v` are the tool's own output on this machine.
The last section is the repository page in a browser (`frames/`), captured live.

There is no audio track and no third-party music or mark.
