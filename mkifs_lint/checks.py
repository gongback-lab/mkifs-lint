"""Structural checks for a parsed mkifs buildfile.

Two kinds of result are produced:

  diagnostics  something mkifs would reject, or would accept with a trap
  layout       the image path list, in the order the entries put files there

The layout check is the part mkifs itself does not do for you: a
[type=link] entry whose target is never placed in the image builds fine and
fails at boot on the target device.

Image paths
  A bare file specification (libc.so) is placed under the current prefix,
  which defaults to /proc/boot and changes with [prefix=...]. An explicit
  target (path=host) is used as written and must be absolute. Links use the
  path on the left as written.
"""

from __future__ import annotations

import re

from .parser import Attribute, Buildfile, Diagnostic, Entry, Severity

BOOLEAN_ATTRIBUTES = {
    "autolink",
    "big_pages",
    "bigendian",
    "compress",
    "dupignore",
    "followlink",
    "include",
    "keeplinked",
    "optional",
    "page_align",
    "raw",
    "script",
    "session",
}

VALUE_ATTRIBUTES = {
    "autoso",
    "cd",
    "chain",
    "cksum",
    "dperms",
    "drop",
    "filter",
    "gid",
    "ifs_csa",
    "image",
    "keepsection",
    "linker",
    "module",
    "mount",
    "mtime",
    "pagesizes",
    "perms",
    "phys_align",
    "physical",
    "prefix",
    "ram",
    "search",
    "sha256",
    "sha512",
    "type",
    "uid",
    "virtual",
}

FILE_TYPES = {"file", "dir", "link", "fifo"}
SPECIAL_SECTIONS = {".script", ".bootstrap", ".altboot", ".boot", ".inittab"}
DEFAULT_PREFIX = "/proc/boot/"
_OCTAL = re.compile(r"^[0-7]{1,5}$")
_SYMBOLIC_PERMS = re.compile(r"^(?:[ugoa]*[+\-=][rwxXst]*)(?:,[ugoa]*[+\-=][rwxXst]*)*$")
_NUMBER = re.compile(r"^\d+$")
_HEX = re.compile(r"^[0-9a-fA-F]+$")


def effective_targets(buildfile: Buildfile) -> dict[int, str]:
    """Map id(entry) to the path the entry lands on in the image."""
    targets: dict[int, str] = {}
    prefix = DEFAULT_PREFIX
    for entry in buildfile.entries:
        if not entry.spec:
            # A line of attributes only: [prefix=...] changes the default.
            own_prefix = entry.value("prefix")
            if own_prefix:
                prefix = own_prefix if own_prefix.endswith("/") else own_prefix + "/"
            continue
        own_prefix = entry.value("prefix")
        entry_prefix = prefix
        if own_prefix:
            entry_prefix = own_prefix if own_prefix.endswith("/") else own_prefix + "/"

        target = entry.target
        if target is None:
            continue
        if target in SPECIAL_SECTIONS:
            # .bootstrap and .script are sections of the image, not paths in it.
            continue
        if target.startswith("/"):
            targets[id(entry)] = target
        elif (entry.value("type") or "").lower() == "link":
            targets[id(entry)] = target
        elif entry.host is not None:
            # target=host form: the left side is the image path as written.
            targets[id(entry)] = target
        else:
            targets[id(entry)] = entry_prefix + target
    return targets


def check(buildfile: Buildfile) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = list(buildfile.diagnostics)

    file_entries = [entry for entry in buildfile.entries if entry.spec]
    if not buildfile.entries:
        diagnostics.append(
            Diagnostic("MK0401", Severity.ERROR, 1, "the buildfile has no entries", "add at least a bootstrap section or a file list")
        )

    targets = effective_targets(buildfile)
    seen_targets: dict[str, Entry] = {}

    for entry in buildfile.entries:
        if not entry.spec:
            _check_attribute_values_only(entry, diagnostics)
            continue
        _check_attributes(entry, diagnostics)
        _check_spec(entry, diagnostics, targets)

        target = targets.get(id(entry))
        if target:
            if target in seen_targets:
                previous = seen_targets[target]
                diagnostics.append(
                    Diagnostic(
                        "MK0402",
                        Severity.ERROR,
                        entry.line,
                        f"target '{target}' is placed in the image twice (first at line {previous.line})",
                        "remove one entry, or give the second one a different target path",
                    )
                )
            else:
                seen_targets[target] = entry

    _check_bootstrap(buildfile, file_entries, diagnostics)
    _check_links(file_entries, seen_targets, targets, diagnostics)

    diagnostics.sort(key=Diagnostic.sort_key)
    return diagnostics


def _check_attribute_values_only(entry: Entry, diagnostics: list[Diagnostic]) -> None:
    for attribute in entry.attrs:
        if not attribute.boolean:
            _check_attribute_value(entry, attribute, diagnostics)


def _check_attributes(entry: Entry, diagnostics: list[Diagnostic]) -> None:
    for attribute in entry.attrs:
        if attribute.boolean:
            if attribute.name not in BOOLEAN_ATTRIBUTES:
                if attribute.name in VALUE_ATTRIBUTES:
                    diagnostics.append(
                        Diagnostic(
                            "MK0501",
                            Severity.ERROR,
                            entry.line,
                            f"'{attribute.name}' is a value attribute, not a boolean",
                            f"write {attribute.name}=<value> instead of {attribute.sign}{attribute.name}",
                        )
                    )
                else:
                    diagnostics.append(
                        Diagnostic(
                            "MK0502",
                            Severity.WARNING,
                            entry.line,
                            f"unknown boolean attribute '{attribute.sign}{attribute.name}'",
                            "check the attribute list in the mkifs reference",
                        )
                    )
            continue
        if attribute.name not in VALUE_ATTRIBUTES:
            if attribute.name in BOOLEAN_ATTRIBUTES:
                diagnostics.append(
                    Diagnostic(
                        "MK0503",
                        Severity.ERROR,
                        entry.line,
                        f"'{attribute.name}' is a boolean attribute, not a value",
                        f"write {attribute.sign or '+'}{attribute.name} without a value",
                    )
                )
            else:
                diagnostics.append(
                    Diagnostic(
                        "MK0501b",
                        Severity.WARNING,
                        entry.line,
                        f"unknown attribute '{attribute.name}'",
                        "check the attribute list in the mkifs reference",
                    )
                )
            continue
        _check_attribute_value(entry, attribute, diagnostics)


def _check_attribute_value(entry: Entry, attribute: Attribute, diagnostics: list[Diagnostic]) -> None:
    value = attribute.value or ""
    name = attribute.name
    if name == "type":
        if value not in FILE_TYPES:
            diagnostics.append(
                Diagnostic(
                    "MK0504",
                    Severity.ERROR,
                    entry.line,
                    f"type='{value}' is not a file type",
                    "use file, dir, link or fifo",
                )
            )
    elif name in {"perms", "dperms"}:
        if value == "*":
            return
        if not (_OCTAL.match(value) or _SYMBOLIC_PERMS.match(value)):
            diagnostics.append(
                Diagnostic(
                    "MK0505",
                    Severity.ERROR,
                    entry.line,
                    f"{name}='{value}' is not an octal or symbolic permission",
                    "write perms=0644 (octal) or perms=u+rw,g+r (symbolic)",
                )
            )
    elif name in {"uid", "gid"}:
        if not _NUMBER.match(value):
            diagnostics.append(
                Diagnostic(
                    "MK0506",
                    Severity.ERROR,
                    entry.line,
                    f"{name}='{value}' is not a numeric id",
                    "give the numeric user or group id",
                )
            )
    elif name == "search":
        if not value.strip():
            diagnostics.append(
                Diagnostic("MK0507", Severity.ERROR, entry.line, "empty search path", "list at least one directory, for example [search=.:${MKIFS_PATH}]")
            )
            return
        for part in value.split(":"):
            if "\\" in part:
                diagnostics.append(
                    Diagnostic(
                        "MK0508",
                        Severity.WARNING,
                        entry.line,
                        f"search path '{part}' uses a backslash",
                        "use forward slashes; mkifs accepts them on every host",
                    )
                )
    elif name == "prefix":
        if value and not value.endswith("/"):
            diagnostics.append(
                Diagnostic(
                    "MK0509",
                    Severity.WARNING,
                    entry.line,
                    f"prefix '{value}' does not end with a slash",
                    "a prefix is joined to the target path, so end it with /",
                )
            )
    elif name in {"sha256", "sha512"}:
        if not _HEX.match(value):
            diagnostics.append(Diagnostic("MK0510", Severity.ERROR, entry.line, f"{name} is not a hex string", "give the digest as hexadecimal"))
    elif name == "autoso":
        if value not in {"n", "none", "l", "list", "a", "add"}:
            diagnostics.append(
                Diagnostic("MK0511", Severity.ERROR, entry.line, f"autoso='{value}' is not a mode", "use none, list or add")
            )


def _check_spec(entry: Entry, diagnostics: list[Diagnostic], targets: dict[int, str]) -> None:
    if entry.target is None:
        return
    target = entry.target
    is_link = (entry.value("type") or "").lower() == "link"
    explicit_target = entry.host is not None and not entry.inline

    if not entry.inline and target in SPECIAL_SECTIONS and not is_link:
        diagnostics.append(
            Diagnostic(
                "MK0512",
                Severity.WARNING,
                entry.line,
                f"'{target}' is normally an inline section (name = {{ ... }})",
                "did you mean to write the contents in braces?",
            )
        )

    if explicit_target and not target.startswith("/"):
        diagnostics.append(
            Diagnostic(
                "MK0513",
                Severity.WARNING,
                entry.line,
                f"explicit target '{target}' is not an absolute path",
                "the left side of target=host is an image path, so it starts with /",
            )
        )

    if is_link and not entry.host:
        diagnostics.append(
            Diagnostic(
                "MK0514",
                Severity.ERROR,
                entry.line,
                f"link '{target}' has no target",
                "write [type=link] /link=/path/in/image",
            )
        )

    if entry.inline:
        if not (entry.has("script") or entry.has("session")) and target not in SPECIAL_SECTIONS:
            diagnostics.append(
                Diagnostic(
                    "MK0515",
                    Severity.INFO,
                    entry.line,
                    f"inline entry '{target}' is not marked +script or +session",
                    "inline files are usually scripts; check that this is intended",
                )
            )
        if target not in SPECIAL_SECTIONS and not target.startswith("/"):
            diagnostics.append(
                Diagnostic(
                    "MK0516",
                    Severity.WARNING,
                    entry.line,
                    f"inline target '{target}' is not an absolute path",
                    "image paths start with /, for example /proc/boot/startup.sh",
                )
            )
    elif entry.has("script"):
        diagnostics.append(
            Diagnostic(
                "MK0517",
                Severity.WARNING,
                entry.line,
                "+script on an entry that copies a host file",
                "mkifs expects a script section (name = { ... }); remove +script or use braces",
            )
        )

    if entry.host and " " in entry.host and not entry.quoted:
        diagnostics.append(
            Diagnostic(
                "MK0518",
                Severity.WARNING,
                entry.line,
                "host path contains a space but is not quoted",
                "enclose the path in double quotes",
            )
        )


def _check_bootstrap(buildfile: Buildfile, entries: list[Entry], diagnostics: list[Diagnostic]) -> None:
    bootstrap = next((entry for entry in entries if entry.target == ".bootstrap"), None)
    if bootstrap is None:
        diagnostics.append(
            Diagnostic(
                "MK0520",
                Severity.WARNING,
                1,
                "no .bootstrap section",
                "a bootable image needs a bootstrap section that starts the microkernel",
            )
        )
        return
    text = "\n".join(bootstrap.inline_lines).lower()
    if "procnto" not in text:
        diagnostics.append(
            Diagnostic(
                "MK0521",
                Severity.WARNING,
                bootstrap.line,
                "bootstrap does not mention procnto",
                "the bootstrap section normally starts startup-* and then procnto",
            )
        )
    if "startup" not in text:
        diagnostics.append(
            Diagnostic(
                "MK0522",
                Severity.WARNING,
                bootstrap.line,
                "bootstrap does not mention a startup program",
                "the first line is usually startup-x86_64 (or the startup for your board)",
            )
        )


def _check_links(
    entries: list[Entry],
    seen_targets: dict[str, Entry],
    targets: dict[int, str],
    diagnostics: list[Diagnostic],
) -> None:
    for entry in entries:
        if (entry.value("type") or "").lower() != "link" or not entry.host:
            continue
        link_target = entry.host.strip()
        if not link_target.startswith("/"):
            diagnostics.append(
                Diagnostic(
                    "MK0514b",
                    Severity.WARNING,
                    entry.line,
                    f"link target '{link_target}' is not an absolute image path",
                    "the right-hand side of a link is a path inside the image",
                )
            )
            continue
        if link_target not in seen_targets:
            diagnostics.append(
                Diagnostic(
                    "MK0523",
                    Severity.WARNING,
                    entry.line,
                    f"link '{targets.get(id(entry), entry.target)}' points at '{link_target}', which this buildfile never places in the image",
                    "add the file to the buildfile, or confirm that another image provides it",
                )
            )


def image_layout(buildfile: Buildfile) -> list[tuple[int, str, str]]:
    """Return (line, effective target, kind) for every entry that lands in the image."""
    targets = effective_targets(buildfile)
    layout: list[tuple[int, str, str]] = []
    for entry in buildfile.entries:
        if not entry.target:
            continue
        file_type = (entry.value("type") or "file").lower()
        if file_type == "link":
            kind = "link"
        elif entry.inline:
            kind = "inline"
        else:
            kind = file_type
        layout.append((entry.line, targets.get(id(entry), entry.target), kind))
    return layout


def stats(buildfile: Buildfile) -> dict[str, int]:
    counts = {"entries": 0, "inline": 0, "links": 0, "dirs": 0, "files": 0}
    for entry in buildfile.entries:
        if not entry.spec:
            continue
        counts["entries"] += 1
        file_type = (entry.value("type") or "").lower()
        if file_type == "link":
            counts["links"] += 1
        elif file_type == "dir":
            counts["dirs"] += 1
        elif entry.inline:
            counts["inline"] += 1
        else:
            counts["files"] += 1
    return counts
