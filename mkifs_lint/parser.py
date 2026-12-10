"""Parser for QNX mkifs buildfiles (.build).

The grammar comes from the QNX SDP 8.0 Utilities Reference for mkifs:

    [attributes] file_specification

  * both parts are optional
  * attributes are boolean ([+raw], [-optional]) or value ([uid=0])
  * all attributes for one entry share one pair of square brackets
  * a file specification is one of
        path
        target_path= host_path
        target_path= { inline contents }
  * a pound sign starts a comment, but needs a space before it
  * a backslash escapes a newline outside inline files
  * inside an inline file a backslash escapes the next character

This parser is deliberately strict about the parts mkifs will reject and
lenient about the parts it accepts quietly, so that the checker can report
a mistake at the line it happened.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass
class Diagnostic:
    code: str
    severity: Severity
    line: int
    message: str
    hint: str = ""

    def sort_key(self) -> tuple:
        return (self.line, self.code)


@dataclass
class Attribute:
    name: str
    value: str | None
    boolean: bool = False
    sign: str = ""
    conditional: bool = False
    raw: str = ""

    def as_text(self) -> str:
        prefix = "?" if self.conditional else ""
        if self.boolean:
            return f"{prefix}{self.sign}{self.name}"
        return f"{prefix}{self.name}={self.value}"


@dataclass
class Entry:
    line: int
    attrs: list[Attribute] = field(default_factory=list)
    target: str | None = None
    host: str | None = None
    inline: bool = False
    inline_lines: list[str] = field(default_factory=list)
    spec: str = ""
    quoted: bool = False

    def attr(self, name: str) -> Attribute | None:
        for attribute in self.attrs:
            if attribute.name == name:
                return attribute
        return None

    def has(self, name: str) -> bool:
        attribute = self.attr(name)
        return attribute is not None and (not attribute.boolean or attribute.sign == "+")

    def value(self, name: str) -> str | None:
        attribute = self.attr(name)
        return attribute.value if attribute is not None else None


@dataclass
class Buildfile:
    path: str
    entries: list[Entry] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    global_attrs: list[Attribute] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(item.severity is Severity.ERROR for item in self.diagnostics)


_BOOLEAN_SIGNS = "+-?"
_ATTRIBUTE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def strip_comment(line: str) -> str:
    """Remove a buildfile comment.

    A # starts a comment at the beginning of a line or after whitespace, and
    not inside a double quote. mkifs documents that a space must come before
    the pound sign, so "foo#bar" stays part of the word.
    """
    in_quote = False
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"':
            in_quote = not in_quote
            continue
        if char == "#" and not in_quote and (index == 0 or line[index - 1].isspace()):
            return line[:index]
    return line


def _unquote(value: str) -> tuple[str, bool]:
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1], True
    return value, False


def parse_attributes(text: str, line: int, diagnostics: list[Diagnostic]) -> list[Attribute]:
    attributes: list[Attribute] = []
    tokens = text.split()

    # mkifs requires no spaces around '='. Detect that form, report it, and
    # recombine the tokens so the rest of the block is still understood.
    merged: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "=" and merged and index + 1 < len(tokens):
            previous = merged.pop()
            merged.append(f"{previous}={tokens[index + 1]}")
            diagnostics.append(
                Diagnostic(
                    "MK0104",
                    Severity.ERROR,
                    line,
                    f"spaces around '=' in '{previous} = {tokens[index + 1]}'",
                    f"write {previous}={tokens[index + 1]} with no spaces",
                )
            )
            index += 2
            continue
        if token.endswith("=") and index + 1 < len(tokens) and "=" not in token[:-1]:
            merged.append(f"{token}{tokens[index + 1]}")
            diagnostics.append(
                Diagnostic(
                    "MK0104",
                    Severity.ERROR,
                    line,
                    f"space after '=' in '{token} {tokens[index + 1]}'",
                    f"write {token}{tokens[index + 1]} with no spaces",
                )
            )
            index += 2
            continue
        merged.append(token)
        index += 1
    tokens = merged

    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        raw = token
        conditional = False
        if token.startswith("?"):
            conditional = True
            token = token[1:]
        if token.startswith("+") or token.startswith("-"):
            sign = token[0]
            name = token[1:]
            if not name or name[0] in "+-":
                diagnostics.append(
                    Diagnostic(
                        "MK0106",
                        Severity.ERROR,
                        line,
                        f"invalid boolean attribute '{raw}'",
                        "write +name or -name, never +-name",
                    )
                )
                continue
            if "=" in name:
                name, value = name.split("=", 1)
                diagnostics.append(
                    Diagnostic(
                        "MK0102",
                        Severity.WARNING,
                        line,
                        f"boolean attribute '{raw}' carries a value",
                        f"did you mean {name}={value} without the sign?",
                    )
                )
                attributes.append(Attribute(name=name, value=value, conditional=conditional, raw=raw))
                continue
            attributes.append(Attribute(name=name, value=None, boolean=True, sign=sign, conditional=conditional, raw=raw))
            continue
        if "=" in token:
            name, value = token.split("=", 1)
            if not value and index < len(tokens):
                # A value may contain spaces (keepsection=.text .data) only when
                # the following token is not itself an attribute.
                following = tokens[index]
                if "=" not in following and not following.startswith(("+", "-", "?")):
                    value = f"{value} {following}".strip()
                    index += 1
            if not _ATTRIBUTE_NAME.match(name):
                diagnostics.append(
                    Diagnostic("MK0107", Severity.ERROR, line, f"invalid attribute name '{name}'", "attribute names are letters, digits and underscores")
                )
                continue
            attributes.append(Attribute(name=name, value=value, conditional=conditional, raw=raw))
            continue
        diagnostics.append(
            Diagnostic(
                "MK0101",
                Severity.WARNING,
                line,
                f"'{token}' is not an attribute",
                "attributes are +name, -name or name=value; put all of them inside one pair of brackets",
            )
        )
    return attributes


def _split_attr_block(line: str) -> tuple[str | None, str, int]:
    """Split one leading [..] block. Returns (attrs_text, remainder, consumed)."""
    if not line.startswith("["):
        return None, line, 0
    depth = 0
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return line[1:index], line[index + 1 :], index + 1
    return None, line, 0


def parse_buildfile(path: str, text: str) -> Buildfile:
    buildfile = Buildfile(path=path)
    diagnostics = buildfile.diagnostics

    physical = text.splitlines()
    logical: list[tuple[int, str]] = []
    index = 0
    while index < len(physical):
        line = physical[index]
        start = index + 1
        joined = line
        while joined.rstrip().endswith("\\") and not joined.rstrip().endswith("\\\\"):
            joined = joined.rstrip()[:-1]
            index += 1
            if index >= len(physical):
                break
            joined += physical[index]
        logical.append((start, joined))
        index += 1

    entry: Entry | None = None
    inline_active = False
    inline_start_line = 0

    for line_no, raw_line in logical:
        if inline_active:
            stripped = raw_line.strip()
            if stripped == "}" or stripped == "};":
                if entry is None:
                    diagnostics.append(Diagnostic("MK0302", Severity.ERROR, line_no, "closing brace without an open inline file"))
                else:
                    entry.inline_lines = entry.inline_lines  # keep
                    buildfile.entries.append(entry)
                    entry = None
                inline_active = False
                continue
            if stripped.endswith("}") and not stripped.endswith("\\}"):
                diagnostics.append(
                    Diagnostic(
                        "MK0302",
                        Severity.ERROR,
                        line_no,
                        "inline file must close with a brace on a line of its own",
                        "mkifs reads everything up to a line that contains only }",
                    )
                )
            if entry is not None:
                entry.inline_lines.append(raw_line)
            continue

        line = strip_comment(raw_line).rstrip()
        if not line.strip():
            continue

        attrs_text, remainder, consumed = _split_attr_block(line.strip())
        attrs: list[Attribute] = []
        if attrs_text is not None:
            attrs = parse_attributes(attrs_text.strip(), line_no, diagnostics)
            remainder = remainder.strip()
            extra_reported = False
            while remainder.startswith("["):
                if not extra_reported:
                    diagnostics.append(
                        Diagnostic(
                            "MK0103",
                            Severity.ERROR,
                            line_no,
                            "two attribute blocks on one line",
                            "mkifs wants one bracket pair: [uid=5 gid=5] file",
                        )
                    )
                    extra_reported = True
                more_text, remainder, _ = _split_attr_block(remainder)
                if more_text is None:
                    break
                attrs.extend(parse_attributes(more_text.strip(), line_no, diagnostics))
                remainder = remainder.strip()
        else:
            remainder = line.strip()

        if not remainder:
            if attrs_text is not None:
                # Attributes on a line by themselves apply to every later entry.
                buildfile.global_attrs = attrs
                buildfile.entries.append(Entry(line=line_no, attrs=list(attrs), spec=""))
            continue

        spec = remainder
        target: str | None = None
        host: str | None = None
        is_inline = False
        quoted = False

        if spec.endswith("{") and "=" in spec:
            target_part = spec[:-1].rstrip()
            if "=" in target_part:
                target_raw, host_raw = target_part.split("=", 1)
                target, _ = _unquote(target_raw.strip())
                host = host_raw.strip()
                is_inline = True
                if host:
                    diagnostics.append(
                        Diagnostic(
                            "MK0301",
                            Severity.ERROR,
                            line_no,
                            "inline contents must start on the next line",
                            "write 'path = {' and put the contents below it",
                        )
                    )
            else:
                diagnostics.append(Diagnostic("MK0301", Severity.ERROR, line_no, "inline file needs a target path", "write 'path = {'"))
        elif "{" in spec:
            diagnostics.append(
                Diagnostic(
                    "MK0303",
                    Severity.ERROR,
                    line_no,
                    "brace on the same line as the file specification",
                    "open the inline file with 'path = {' and close it on its own line",
                )
            )
            target = spec.split("=")[0].strip() if "=" in spec else spec.strip()
        elif "=" in spec:
            target_raw, host_raw = spec.split("=", 1)
            target, quoted = _unquote(target_raw.strip())
            host = host_raw.strip()
            if not target:
                diagnostics.append(Diagnostic("MK0202", Severity.ERROR, line_no, "missing target path before '='", "write target=host"))
            if not host:
                diagnostics.append(Diagnostic("MK0203", Severity.ERROR, line_no, f"missing host path after '=' for '{target}'", "write target=host"))
        else:
            target, quoted = _unquote(spec)
            host = None

        entry = Entry(line=line_no, attrs=attrs, target=target, host=host, inline=is_inline, spec=spec, quoted=quoted)
        buildfile.global_attrs = attrs if attrs else buildfile.global_attrs
        if is_inline:
            inline_active = True
            inline_start_line = line_no
        else:
            buildfile.entries.append(entry)
            entry = None

    if inline_active:
        diagnostics.append(
            Diagnostic(
                "MK0304",
                Severity.ERROR,
                inline_start_line,
                "inline file is never closed",
                "add a closing brace on a line of its own",
            )
        )
        if entry is not None:
            buildfile.entries.append(entry)

    for diagnostic in buildfile.diagnostics:
        if diagnostic.severity is Severity.ERROR:
            continue
    buildfile.diagnostics.sort(key=Diagnostic.sort_key)
    return buildfile
