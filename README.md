# mkifs-lint

A static checker for QNX `mkifs` buildfiles (`.build`), for developers who build QNX system images and would rather find a mistake at the line it happened than in a boot that never comes up.

Submitted to the [QNX Global Hackathon](https://qnx.devpost.com/) in the **Developer Tooling & Host Tools** category.

Demo (1:31, recorded live in a terminal): https://youtu.be/JO7UixIgbBw

```console
$ python3 -m mkifs_lint images/qemu-x86_64.build
mkifs-lint 0.1.0  images/qemu-x86_64.build
  entries : 8 (4 files, 1 links, 1 dirs, 2 inline)
  result  : 0 error(s), 0 warning(s), 0 note(s)

IMAGE LAYOUT
  .bootstrap                                   inline  line 10
  .script                                      inline  line 15
  /bin/sh                                      link    line 23
  /tmp                                         dir     line 25
  /proc/boot/rtwatch                           file    line 27
  /proc/boot/libc.so                           file    line 29
  /proc/boot/libm.so                           file    line 30
  /proc/boot/ksh                               file    line 31

SUMMARY: 0 error(s), 0 warning(s), 0 note(s) - no problem found
```

## Why this exists

A QNX system image is described by a buildfile that `mkifs` reads line by line, and `mkifs` is strict in ways its error messages do not explain. `[uid=0] [gid=0] file` looks reasonable and fails because all attributes must share one bracket pair. `[perms=999]` fails at the end of a long build. A `[type=link]` whose right-hand side is never placed in the image builds without a complaint and fails on the target, at boot, on the device you cannot reach.

The feedback loop for a buildfile is the whole build. This tool closes it to a second:

- it parses the file with the grammar from the QNX SDP 8.0 Utilities Reference,
- reports the mistakes `mkifs` would reject, with the line and a hint that says what to write instead,
- reports the traps `mkifs` accepts quietly (a link to a file nothing puts in the image, a duplicate target, a `+script` on a copied file),
- and prints the image layout the entries produce, so the path list can be read before the image is built.

It is a host tool: Python 3.9 or newer, no dependencies, no QNX installation needed to run it. It runs on the Linux, Windows or macOS machine where `mkifs` runs.

## Install

```bash
git clone https://github.com/gongback-lab/mkifs-lint.git
cd mkifs-lint
python3 -m mkifs_lint --version
```

There is nothing to install. To use it as a command, put this in your shell profile:

```bash
alias mkifs-lint='python3 -m mkifs_lint'
```

or use the module form in a build script:

```bash
python3 -m mkifs_lint "$QNX_TARGET/../images/my-image.build" || exit 1
```

## Usage

```
python3 -m mkifs_lint [options] BUILDFILE [BUILDFILE ...]

  --json          machine-readable output for CI
  --strict        exit non-zero on warnings too
  --no-layout     skip the image layout section
  --max-layout N  how many layout lines to print (default 40)
  --version       print the version
```

Exit codes:

| Code | Meaning |
| --- | --- |
| 0 | no error; warnings may still be present |
| 1 | an error was found, so `mkifs` would reject the buildfile |
| 2 | the file could not be read |
| 3 | `--strict` was given and a warning was found |

### In a build

```bash
#!/bin/sh
# build-image.sh
set -e
python3 -m mkifs_lint images/my-image.build
mkifs -v images/my-image.build ifs-my-image.bin
```

### In CI

```yaml
- name: Check the QNX image buildfile
  run: python3 -m mkifs_lint images/*.build --strict --json > buildfile-report.json
```

## What it checks

Errors are things `mkifs` rejects. Warnings are things it accepts but that usually mean a broken image.

| Code | Severity | Check |
| --- | --- | --- |
| MK0103 | error | two attribute blocks on one line (`[uid=0] [gid=0]`) |
| MK0104 | error | spaces around `=` in an attribute (`[perms = 0755]`) |
| MK0106 | error | invalid boolean attribute (`+-bigendian`) |
| MK0107 | error | invalid attribute name |
| MK0301 | error | inline contents on the same line as `path = {` |
| MK0303 | error | brace on the same line as the file specification |
| MK0304 | error | inline file is never closed |
| MK0401 | error | the buildfile has no entries |
| MK0402 | error | the same target path is placed in the image twice |
| MK0501 | error | a value attribute written as a boolean (`+type`) |
| MK0503 | error | a boolean attribute written with a value (`[optional=true]`) |
| MK0504 | error | `type=` is not `file`, `dir`, `link` or `fifo` |
| MK0505 | error | `perms=` / `dperms=` is not octal or symbolic |
| MK0506 | error | `uid=` / `gid=` is not numeric |
| MK0507 | error | empty `search=` |
| MK0510 | error | `sha256=` / `sha512=` is not hexadecimal |
| MK0511 | error | `autoso=` is not `none`, `list` or `add` |
| MK0514 | error | `[type=link]` without a target |
| MK0520 | warning | no `.bootstrap` section |
| MK0521 | warning | the bootstrap does not mention `procnto` |
| MK0522 | warning | the bootstrap does not mention a startup program |
| MK0523 | warning | a link points at a path this buildfile never places in the image |
| MK0513 | warning | an explicit `target=host` target is not absolute |
| MK0516 | warning | an inline target is not an absolute path |
| MK0517 | warning | `+script` on an entry that copies a host file |
| MK0518 | warning | a host path with a space is not quoted |
| MK0508 | warning | a search path uses backslashes |
| MK0509 | warning | `prefix=` does not end with a slash |
| MK0501b | warning | unknown attribute |
| MK0502 | warning | unknown boolean attribute |
| MK0515 | note | an inline entry is not marked `+script` or `+session` |

## How the image layout is computed

A line without `=` names a file on the host and puts it at the current prefix, which is `/proc/boot` until a `[prefix=...]` attribute changes it. A line with `=` names the image path on the left and the host path on the right. That distinction decides where a file lands and whether a link is dangling:

```
ksh                                -> /proc/boot/ksh
[prefix=/usr/bin/]
tool                               -> /usr/bin/tool
[type=link] /bin/sh=/proc/boot/ksh -> /bin/sh, satisfied because ksh is above
```

The layout section prints the result, in image order, so a review of the image does not need a build.

## Design notes

- **A real parser, not a pile of regular expressions.** The checker walks the file with the same state transitions `mkifs` uses: attributes before the file specification, inline files opened by `path = {` and closed by a brace alone on a line, comments that need whitespace before the `#`, and backslash-newline continuation outside inline files. The tests include the cases where a regular expression gets this wrong.
- **The prefix is tracked as state.** Bare entries resolve against the current prefix, so duplicate detection and the dangling-link check compare real image paths, not the text of the line.
- **Recovery after an error.** `[uid=0] [gid=0] file` produces one error, then the parser merges the blocks and continues, so a single mistake does not bury the rest of the report in noise.
- **Suggestions, not just complaints.** Every diagnostic carries the form to write instead.

## Tests

```console
$ python3 -m unittest discover -s tests -v
...
Ran 37 tests in 0.09s
OK
```

The suite covers the parser (comments, quoting, continuation, inline blocks, attribute lines), every error code, the layout resolution across a prefix change, the dangling-link check, and the exit codes of the command line, including the JSON output a CI job would read.

## Limits

- It is a static check of the buildfile. It does not read the host file system, so it cannot tell you that a file named in the buildfile is missing from `$QNX_TARGET`; `mkifs` does that part.
- It cannot know what another image or the base image already provides, so a dangling-link warning near the end of a buildfile may be a false positive when a second image supplies the file.
- The `virtual=`, `image=` and `physical=` values are passed through without semantic validation.
- **This build was not run against `mkifs` itself.** The development environment for this submission could not install the QNX SDP (the QNX Software Center installer is gated behind a myQNX session and the download exceeded the browser limit in that environment), so the checks are validated against the published `mkifs` grammar and the test suite, not against a live `mkifs` binary. The grammar, attribute names and file-type values come from the QNX SDP 8.0 Utilities Reference for `mkifs`, and the whole tool is ordinary host Python, so running it next to a real SDP is the natural first step for a user.

## Repository layout

```
mkifs_lint/        the tool: parser, checks, report, command line
tests/             37 unit tests and a fixture
images/            a clean QEMU x86_64 buildfile used by the tests
examples/          a buildfile full of the mistakes the tool reports
```

## License

MIT. See [LICENSE](LICENSE).
