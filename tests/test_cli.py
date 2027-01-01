import contextlib
import io
import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from pdf_text_torture.cases import CASES
from pdf_text_torture.cli import main
from tools.split_issues import split

ROOT = Path(__file__).parent.parent
NAIVE = [sys.executable, str(ROOT / "examples" / "naive.py")]


def call(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


class CliTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name)

    def script(self, body):
        path = self.dir / "extractor.py"
        path.write_text(textwrap.dedent(body), encoding="utf-8")
        return [sys.executable, path]

    def oracle(self):
        """Cheats by reading the ground truth that sits beside the PDF."""
        return self.script("""
            import json, pathlib, sys
            record = json.loads(pathlib.Path(sys.argv[1]).with_suffix(".json")
                                .read_text(encoding="utf-8"))
            sys.stdout.buffer.write(record["expected"].encode("utf-8"))
        """)

    def test_perfect_extractor_passes_everything(self):
        code, out, _ = call("run", "--strict", "--", *self.oracle(), "{pdf}")
        self.assertEqual(code, 0, out)
        self.assertIn(f"{len(CASES)}/{len(CASES)} passed", out)

    def test_naive_example_passes_the_control_and_fails_others(self):
        code, out, _ = call("run", "--json", "--", *NAIVE)
        report = json.loads(out)
        status = {r["id"]: r["passed"] for r in report["results"]}
        self.assertEqual(code, 1)
        self.assertTrue(status["baseline-latin"])
        self.assertFalse(status["two-columns"])
        self.assertFalse(report["ok"])

    def test_scrambled_stream_order_reports_word_order(self):
        code, out, _ = call("run", "--case", "scrambled-stream-order",
                            "--", *NAIVE)
        self.assertEqual(code, 1, out)
        self.assertIn("word order", out)

    def test_allow_tolerates_known_failures(self):
        code, out, _ = call("run", "--case", "two-columns", "--allow", "two-columns",
                            "--", *NAIVE)
        self.assertEqual(code, 0)
        self.assertIn("KNOWN two-columns", out)

    def test_allow_points_out_fixed_cases(self):
        code, out, _ = call("run", "--case", "baseline-latin", "--allow", "baseline-latin",
                            "--", *NAIVE)
        self.assertEqual(code, 0)
        self.assertIn("now passes", out)

    def test_strict_rejects_compat(self):
        lig = self.script('import sys; sys.stdout.buffer.write('
                          '"The o\\ufb03ce sta\\ufb00 \\ufb01led \\ufb01ve e\\ufb03cient '
                          'work\\ufb02ow o\\ufb00ers".encode())')
        args = ["run", "--case", "ligature-tounicode"]
        self.assertEqual(call(*args, "--", *lig)[0], 0)
        self.assertEqual(call(*args, "--strict", "--", *lig)[0], 1)

    def test_out_placeholder_reads_the_file(self):
        writer = self.script("import sys; open(sys.argv[2], 'w').write("
                             "'Plain Helvetica text. If this case fails, fix your command first.')")
        code, out, _ = call("run", "--case", "baseline-latin", "--", *writer, "{pdf}", "{out}")
        self.assertEqual(code, 0, out)

    def test_crash_and_timeout_are_errors(self):
        crash = self.script("import sys; sys.exit('boom')")
        code, out, _ = call("run", "--case", "baseline-latin", "--", *crash)
        self.assertEqual(code, 1)
        self.assertIn("exit 1: boom", out)
        slow = self.script("import time; time.sleep(30)")
        code, out, _ = call("run", "--case", "baseline-latin", "--timeout", "0.3", "--", *slow)
        self.assertEqual(code, 1)
        self.assertIn("timed out", out)

    def test_crash_is_not_mistaken_for_honest_silence(self):
        crash = self.script("import sys; sys.exit(3)")
        self.assertEqual(call("run", "--case", "tounicode-missing-opaque", "--", *crash)[0], 1)

    def test_usage_errors_exit_2(self):
        for argv in (["run"], ["run", "--", "no-such-extractor-command"],
                     ["run", "--case", "nope", "--", *NAIVE],
                     ["run", "--corpus", self.dir, "--", *NAIVE],
                     ["check", self.dir]):
            with self.subTest(argv=argv):
                code, _, err = call(*argv)
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith("pdf-text-torture: "))

    def test_generate_check_and_custom_corpus(self):
        target = self.dir / "made"
        self.assertEqual(call("generate", target)[0], 0)
        self.assertEqual(call("check", target)[0], 0)
        self.assertEqual(call("run", "--corpus", target, "--", *self.oracle())[0], 0)
        (target / "baseline-latin.pdf").write_bytes(b"%PDF-1.7\n")
        self.assertEqual(call("check", target)[0], 1)

    def test_list_shows_every_case(self):
        out = call("list")[1]
        self.assertTrue(all(case.id in out for case in CASES))


class RepositoryTest(unittest.TestCase):
    def test_issue_file_splits_into_titles_and_bodies(self):
        issues = split((ROOT / "ISSUES.md").read_text(encoding="utf-8"))
        self.assertIn(len(issues), (6, 7))
        for title, body in issues:
            self.assertTrue(title and "Done when" in body, title)

    def test_readme_names_every_case(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertEqual([c.id for c in CASES if f"`{c.id}`" not in readme], [])


if __name__ == "__main__":
    unittest.main()
