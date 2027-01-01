import json
import re
import tempfile
import unittest
from pathlib import Path

from pdf_text_torture.cases import BY_ID, CASES
from pdf_text_torture.check import problems
from pdf_text_torture.compare import compare, normalize
from pdf_text_torture.corpus import generate, load
from pdf_text_torture.fonts import SynthFont

CORPUS = Path(__file__).parent.parent / "corpus"


def stream_order_text(case_id: str) -> str:
    """What you get by applying ToUnicode to the codes in painting order."""
    data = BY_ID[case_id].build()
    mapping = {code: bytes.fromhex(text.decode()).decode("utf-16-be")
               for code, text in re.findall(rb"^<([0-9A-F]{4})> <([0-9A-F]+)>$", data, re.M)}
    text = ""
    for shown in re.findall(rb"<([0-9A-F]+)> Tj", data):
        text += "".join(mapping[shown[i:i + 4]] for i in range(0, len(shown), 4))
    return text


class CorpusTest(unittest.TestCase):
    def test_ids_are_unique_and_metadata_is_valid(self):
        self.assertEqual(len(BY_ID), len(CASES))
        for case in CASES:
            with self.subTest(case.id):
                self.assertRegex(case.id, r"^[a-z0-9-]+$")
                self.assertIn(case.recovery, ("spec", "heuristic", "impossible"))
                self.assertEqual(case.recovery == "impossible", case.expected == "")
                self.assertEqual(case.recovery == "impossible", bool(case.rendered))
                self.assertTrue(case.why)

    def test_every_pdf_is_well_formed(self):
        for case in CASES:
            with self.subTest(case.id):
                self.assertEqual(problems(case.build()), [])

    def test_committed_corpus_matches_the_generator(self):
        with tempfile.TemporaryDirectory() as directory:
            fresh = Path(directory)
            generate(fresh)
            self.assertEqual({p.name for p in CORPUS.iterdir()},
                             {p.name for p in fresh.iterdir()})
            for path in fresh.iterdir():
                with self.subTest(path.name):
                    self.assertEqual((CORPUS / path.name).read_bytes(), path.read_bytes(),
                                     "run: python3 -m pdf_text_torture generate corpus")

    def test_load_rejects_incomplete_ground_truth(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "x.json").write_text(json.dumps({"id": "x"}))
            with self.assertRaisesRegex(ValueError, "missing"):
                load(Path(directory))

    def test_missing_pixel_glyph_is_a_clear_error(self):
        with self.assertRaisesRegex(ValueError, "no pixel glyph"):
            SynthFont("X").latin("@")


class TrapsAreArmedTest(unittest.TestCase):
    """Guards against a case that quietly stops testing its failure mode."""

    def test_stream_order_is_right_where_tounicode_suffices(self):
        for case_id in ("ligature-tounicode", "devanagari-conjuncts", "tounicode-surrogate-pair"):
            with self.subTest(case_id):
                self.assertEqual(stream_order_text(case_id), BY_ID[case_id].expected)

    def test_stream_order_is_wrong_where_reordering_is_needed(self):
        for case_id in ("rtl-hebrew", "rtl-mixed-digits", "rtl-arabic-lam-alef",
                        "devanagari-prebase-i", "devanagari-actualtext"):
            with self.subTest(case_id):
                self.assertNotEqual(normalize(stream_order_text(case_id)),
                                    normalize(BY_ID[case_id].expected))

    def test_reversing_characters_breaks_only_the_harder_rtl_cases(self):
        self.assertEqual(stream_order_text("rtl-hebrew")[::-1], BY_ID["rtl-hebrew"].expected)
        self.assertIn("052", stream_order_text("rtl-mixed-digits")[::-1])
        self.assertNotEqual(stream_order_text("rtl-arabic-lam-alef")[::-1],
                            BY_ID["rtl-arabic-lam-alef"].expected)

    def test_presentation_forms_are_compat_not_exact(self):
        text = stream_order_text("ligature-presentation-forms")
        self.assertIn("ﬃ", text)
        record = {"recovery": "spec", "expected": BY_ID["ligature-tounicode"].expected}
        self.assertEqual(compare(record, text).status, "compat")

    def test_missing_tounicode_cases_have_none(self):
        for case_id in ("ligature-glyph-names", "tounicode-missing-cmap",
                        "tounicode-missing-opaque"):
            with self.subTest(case_id):
                self.assertNotIn(b"/ToUnicode", BY_ID[case_id].build())

    def test_only_the_recoverable_case_has_a_cmap_table(self):
        self.assertIn(b"cmap", BY_ID["tounicode-missing-cmap"].build())
        self.assertNotIn(b"cmap", BY_ID["tounicode-missing-opaque"].build())

    def test_surrogate_pair_case_writes_utf16_surrogates(self):
        data = BY_ID["tounicode-surrogate-pair"].build()
        self.assertIn(b"> <D835DC9C>", data)

    def test_actualtext_holds_the_logical_words(self):
        case = BY_ID["devanagari-actualtext"]
        words = [bytes.fromhex(h.decode()).decode("utf-16")
                 for h in re.findall(rb"/ActualText <([0-9A-F]+)>", case.build())]
        self.assertEqual(" ".join(words), case.expected)

    def test_rotated_cases_differ_only_in_the_rotate_key(self):
        page, text = (BY_ID[i].build() for i in ("rotated-page-90", "rotated-text-90"))
        self.assertIn(b"/Rotate 90", page)
        self.assertNotIn(b"/Rotate", text)
        self.assertEqual(re.findall(rb"^BT.*$", page, re.M), re.findall(rb"^BT.*$", text, re.M))

    def test_gap_case_never_draws_a_space(self):
        content = re.search(rb"\[(.*)\] TJ", BY_ID["spaces-from-gaps"].build())[1]
        self.assertFalse(any(b" " in s for s in re.findall(rb"\((.*?)\)", content)))


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.good = BY_ID["ligature-tounicode"].build()

    def test_detects_shifted_offsets(self):
        self.assertTrue(problems(self.good.replace(b"1 0 obj", b" 1 0 obj", 1)))

    def test_detects_wrong_stream_length(self):
        length = re.search(rb"/Length (\d+)", self.good)[1]
        wrong = b"%0*d" % (len(length), int(length) - 1)
        found = problems(self.good.replace(b"/Length " + length, b"/Length " + wrong, 1))
        self.assertTrue(any("stream /Length" in p for p in found), found)

    def test_detects_dangling_reference(self):
        found = problems(self.good.replace(b"/Pages 2 0 R", b"/Pages 99 0 R".ljust(12), 1))
        self.assertTrue(found)

    def test_detects_truncation(self):
        self.assertTrue(problems(self.good[:-10]))


if __name__ == "__main__":
    unittest.main()
