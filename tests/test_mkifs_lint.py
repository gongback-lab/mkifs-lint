"""Tests for mkifs-lint.

Run:  python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mkifs_lint import checks, parse_buildfile  # noqa: E402
from mkifs_lint.cli import main  # noqa: E402
from mkifs_lint.parser import Severity  # noqa: E402


def lint(text: str):
    buildfile = parse_buildfile("test.build", text)
    buildfile.diagnostics = checks.check(buildfile)
    return buildfile


def codes(buildfile) -> list[str]:
    return [item.code for item in buildfile.diagnostics]


def errors(buildfile) -> list[str]:
    return [item.code for item in buildfile.diagnostics if item.severity is Severity.ERROR]


CLEAN = """\
[search=.:${QNX_TARGET}/x86_64/lib]

[virtual=x86_64,multiboot] .bootstrap = {
    startup-x86_64 -v
    procnto-smp-instr
}

[+script] .script = {
    display_msg "ready"
}

[type=link] /bin/sh=/proc/boot/ksh
app
ksh
"""


class CleanBuildfile(unittest.TestCase):
    def test_clean_file_has_no_error(self):
        buildfile = lint(CLEAN)
        self.assertEqual(errors(buildfile), [])

    def test_layout_resolves_the_default_prefix(self):
        buildfile = lint(CLEAN)
        layout = {target: kind for _, target, kind in checks.image_layout(buildfile)}
        self.assertIn("/proc/boot/ksh", layout)
        self.assertIn("/proc/boot/app", layout)
        self.assertEqual(layout["/bin/sh"], "link")

    def test_stats(self):
        buildfile = lint(CLEAN)
        stats = checks.stats(buildfile)
        self.assertEqual(stats["entries"], 5)
        self.assertEqual(stats["links"], 1)
        self.assertEqual(stats["inline"], 2)


class Parser(unittest.TestCase):
    def test_comment_needs_space_before_hash(self):
        buildfile = lint("/proc/boot/a # trailing comment\n/proc/boot/b#not-a-comment\n")
        targets = [target for _, target, _ in checks.image_layout(buildfile)]
        self.assertEqual(targets, ["/proc/boot/a", "/proc/boot/b#not-a-comment"])

    def test_attribute_on_its_own_line_applies_to_all_later_entries(self):
        text = "[prefix=/usr/bin/]\napp\ntool\n"
        buildfile = lint(text)
        targets = [target for _, target, _ in checks.image_layout(buildfile)]
        self.assertEqual(targets, ["/usr/bin/app", "/usr/bin/tool"])

    def test_inline_block_is_not_parsed_for_attributes(self):
        text = "[+script] .script = {\n    FOO=[bar]\n    echo done\n}\n/proc/boot/app\n"
        buildfile = lint(text)
        self.assertNotIn("MK0101", codes(buildfile))
        self.assertNotIn("MK0103", codes(buildfile))

    def test_quoted_host_path_with_space(self):
        text = '"/proc/boot/my app"=/host/path with space/app\n'
        buildfile = lint(text)
        self.assertNotIn("MK0518", codes(buildfile))

    def test_line_continuation_joins_entries(self):
        text = "/proc/boot/one \\\n /proc/boot/two\n"
        buildfile = lint(text)
        self.assertEqual(len(buildfile.entries), 1)

    def test_unclosed_inline_block_is_reported(self):
        text = "[+script] .script = {\n    echo hello\n"
        buildfile = lint(text)
        self.assertIn("MK0304", codes(buildfile))

    def test_inline_contents_on_the_opening_line(self):
        text = "[+script] .script = { echo hello\n}\n"
        buildfile = lint(text)
        self.assertIn("MK0303", codes(buildfile))


class AttributeChecks(unittest.TestCase):
    def test_two_blocks(self):
        buildfile = lint("[uid=0] [gid=0] /proc/boot/app\n")
        self.assertIn("MK0103", errors(buildfile))

    def test_spaces_around_equals(self):
        buildfile = lint("[perms = 0755] /proc/boot/app\n")
        self.assertIn("MK0104", errors(buildfile))

    def test_unknown_attribute(self):
        buildfile = lint("[owner=root] /proc/boot/app\n")
        self.assertIn("MK0501b", codes(buildfile))
        self.assertEqual(errors(buildfile), [])

    def test_boolean_written_as_value(self):
        buildfile = lint("[optional=true] /proc/boot/app\n")
        self.assertIn("MK0503", errors(buildfile))

    def test_value_written_as_boolean(self):
        buildfile = lint("[+type] /proc/boot/app\n")
        self.assertIn("MK0501", errors(buildfile))

    def test_bad_type(self):
        buildfile = lint("[type=symlink] /bin/x=/y\n")
        self.assertIn("MK0504", errors(buildfile))

    def test_bad_perms(self):
        buildfile = lint("[perms=999] /proc/boot/app\n")
        self.assertIn("MK0505", errors(buildfile))

    def test_symbolic_perms_are_accepted(self):
        buildfile = lint("[perms=u+rw,g+r] /proc/boot/app\n")
        self.assertNotIn("MK0505", codes(buildfile))

    def test_numeric_uid(self):
        buildfile = lint("[uid=root] /proc/boot/app\n")
        self.assertIn("MK0506", errors(buildfile))

    def test_empty_search(self):
        buildfile = lint("[search=]\n/proc/boot/app\n")
        self.assertIn("MK0507", errors(buildfile))

    def test_backslash_in_search_path(self):
        buildfile = lint("[search=C:\\qnx\\lib]\n/proc/boot/app\n")
        self.assertIn("MK0508", codes(buildfile))

    def test_prefix_without_slash(self):
        buildfile = lint("[prefix=/usr/bin]\n/proc/boot/app\n")
        self.assertIn("MK0509", codes(buildfile))


class StructureChecks(unittest.TestCase):
    def test_duplicate_target(self):
        buildfile = lint("/proc/boot/app\n/proc/boot/app\n")
        self.assertIn("MK0402", errors(buildfile))

    def test_same_name_under_different_prefix_is_not_duplicate(self):
        buildfile = lint("/a/app\n[prefix=/b/]\napp\n")
        self.assertNotIn("MK0402", codes(buildfile))

    def test_link_without_target(self):
        buildfile = lint("[type=link] /bin/ksh\n")
        self.assertIn("MK0514", errors(buildfile))

    def test_dangling_link(self):
        buildfile = lint("[type=link] /bin/cat=/proc/boot/cat\n")
        self.assertIn("MK0523", codes(buildfile))

    def test_link_to_a_file_in_the_image_is_not_dangling(self):
        buildfile = lint("cat\n[type=link] /bin/cat=/proc/boot/cat\n")
        self.assertNotIn("MK0523", codes(buildfile))

    def test_missing_bootstrap(self):
        buildfile = lint("/proc/boot/app\n")
        self.assertIn("MK0520", codes(buildfile))

    def test_bootstrap_without_procnto(self):
        buildfile = lint(".bootstrap = {\n    startup-x86_64\n    some-other-kernel\n}\n")
        self.assertIn("MK0521", codes(buildfile))

    def test_script_on_a_copied_file(self):
        buildfile = lint("[+script] /proc/boot/app\n")
        self.assertIn("MK0517", codes(buildfile))

    def test_explicit_relative_target(self):
        buildfile = lint("bin/app=/host/app\n")
        self.assertIn("MK0513", codes(buildfile))

    def test_empty_buildfile(self):
        buildfile = lint("\n# only a comment\n")
        self.assertIn("MK0401", errors(buildfile))


class CommandLine(unittest.TestCase):
    def test_clean_file_exits_zero(self):
        code = main([str(ROOT / "images" / "qemu-x86_64.build"), "--no-layout"])
        self.assertEqual(code, 0)

    def test_broken_file_exits_one(self):
        code = main([str(ROOT / "examples" / "broken.build"), "--no-layout"])
        self.assertEqual(code, 1)

    def test_json_output_is_parseable(self):
        result = subprocess.run(
            [sys.executable, "-m", "mkifs_lint", str(ROOT / "examples" / "broken.build"), "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["tool"], "mkifs-lint")
        self.assertGreater(len(payload["buildfiles"][0]["diagnostics"]), 0)

    def test_missing_file_exits_two(self):
        code = main(["/nonexistent/buildfile.build"])
        self.assertEqual(code, 2)

    def test_strict_turns_warnings_into_exit_three(self):
        fixture = ROOT / "tests" / "fixtures" / "warning-only.build"
        code = main([str(fixture), "--strict", "--no-layout"])
        self.assertEqual(code, 3)


if __name__ == "__main__":
    unittest.main()
