"""The corpus. Each case isolates one failure mode in one small PDF.

`recovery` says how fair it is to expect the right answer:
  spec        everything needed is in the PDF, in the places ISO 32000 defines
  heuristic   recoverable, but the extractor has to infer something
  impossible  the PDF does not say what the text is; only silence is honest
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .fonts import SynthFont, hex_codes
from .pdf import PAGE_W, PDF, literal, text_at


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    title: str
    recovery: str
    expected: str
    why: str
    build: Callable[[], bytes]
    rendered: str | None = None  # what a human sees, when expected is empty


CASES: list[Case] = []


def case(id: str, category: str, title: str, recovery: str, expected: str, why: str,
         rendered: str | None = None):
    def register(build: Callable[[], bytes]) -> Callable[[], bytes]:
        CASES.append(Case(id, category, title, recovery, expected, why, build, rendered))
        return build
    return register


def _finish(pdf: PDF, operators: list[str], rotate: int = 0) -> bytes:
    pdf.add_page(operators, rotate)
    return pdf.to_bytes()


# -- control ---------------------------------------------------------------

BASELINE = "Plain Helvetica text.\nIf this case fails, fix your command first."


@case("baseline-latin", "control", "Plain Helvetica, nothing tricky", "spec", BASELINE,
      "A control. If it fails, the extractor command is wrong, not the extractor.")
def _baseline() -> bytes:
    pdf = PDF()
    font = pdf.helvetica()
    return _finish(pdf, [text_at(font, 14, 72, 760 - 20 * i, literal(line))
                         for i, line in enumerate(BASELINE.split("\n"))])


# -- ligatures -------------------------------------------------------------

LIGATURES = "The office staff filed five efficient workflow offers"
_LIGATURE_FORMS = {"ffi": "ﬃ", "ff": "ﬀ", "fi": "ﬁ", "fl": "ﬂ"}


def _split_ligatures(text: str) -> list[str]:
    parts, i = [], 0
    while i < len(text):
        part = next((lig for lig in _LIGATURE_FORMS if text.startswith(lig, i)), text[i])
        parts.append(part)
        i += len(part)
    return parts


def _ligature_font(names: dict[str, str] | None = None,
                   presentation: bool = False) -> tuple[SynthFont, list[int]]:
    font, gids, parts = SynthFont("Liga"), {}, _split_ligatures(LIGATURES)
    for part in parts:
        if part not in gids:
            name = (names or {}).get(part, "space" if part == " " else part)
            text = _LIGATURE_FORMS.get(part, part) if presentation else part
            gids[part] = font.latin(part, name=name, unicode_text=text)
    return font, [gids[p] for p in parts]


@case("ligature-tounicode", "ligatures", "One ligature glyph maps to several letters",
      "spec", LIGATURES,
      "ToUnicode maps the single ffi glyph to three characters. Extractors that assume "
      "one code gives one character drop letters ('ofce').")
def _ligature_tounicode() -> bytes:
    pdf = PDF()
    font, gids = _ligature_font()
    name = font.embed_composite(pdf)
    return _finish(pdf, [text_at(name, 12, 72, 760, hex_codes(gids))])


@case("ligature-presentation-forms", "ligatures", "ToUnicode uses U+FB00..FB03", "spec",
      LIGATURES,
      "ToUnicode maps ligature glyphs to the compatibility characters U+FB00..FB03. Copying "
      "them through is faithful to the file, but a search for 'office' then misses. Reported "
      "as 'compat' unless the output is folded to plain letters.")
def _ligature_presentation() -> bytes:
    pdf = PDF()
    font, gids = _ligature_font(presentation=True)
    name = font.embed_composite(pdf)
    return _finish(pdf, [text_at(name, 12, 72, 760, hex_codes(gids))])


@case("ligature-glyph-names", "ligatures", "No ToUnicode, only names like f_f_i",
      "heuristic", LIGATURES,
      "The font has no ToUnicode; codes lead to glyph names through /Differences. fi and fl "
      "are standard names, but f_f and f_f_i must be split at the underscore as the Adobe "
      "Glyph List specification describes.")
def _ligature_names() -> bytes:
    pdf = PDF()
    font, gids = _ligature_font({"ffi": "f_f_i", "ff": "f_f"})
    name = font.embed_simple_by_name(pdf)
    return _finish(pdf, [text_at(name, 12, 72, 760, hex_codes(gids, 2))])


# -- missing ToUnicode -----------------------------------------------------

NO_UNICODE = "Invoice total 4250 due Friday"


def _shifted_font() -> tuple[SynthFont, list[int]]:
    # Glyph id = ASCII - 29, so a wrong guess yields shifted, plausible garbage.
    font = SynthFont("NoUni")
    for char in sorted(set(NO_UNICODE)):
        font.latin(char, gid=ord(char) - 29)
    return font, [ord(c) - 29 for c in NO_UNICODE]


@case("tounicode-missing-cmap", "missing-tounicode",
      "No ToUnicode, but the embedded font has a cmap", "heuristic", NO_UNICODE,
      "An Identity-H font without ToUnicode. ISO 32000 gives no route to Unicode, yet the "
      "embedded TrueType cmap can be inverted from glyph id back to character.")
def _missing_with_cmap() -> bytes:
    pdf = PDF()
    font, gids = _shifted_font()
    name = font.embed_composite(pdf, to_unicode=False, cmap=True)
    return _finish(pdf, [text_at(name, 14, 72, 760, hex_codes(gids))])


@case("tounicode-missing-opaque", "missing-tounicode",
      "No ToUnicode, no cmap, no glyph names", "impossible", "",
      "Nothing in the file links glyphs to characters. Passing means NOT inventing letters or "
      "digits: empty output, U+FFFD, private-use characters and (cid:N) markers are all fine, "
      "and so is an OCR fallback that reads the rendered text.", rendered=NO_UNICODE)
def _missing_opaque() -> bytes:
    pdf = PDF()
    font, gids = _shifted_font()
    name = font.embed_composite(pdf, to_unicode=False, cmap=False)
    return _finish(pdf, [text_at(name, 14, 72, 760, hex_codes(gids))])


# -- rotation --------------------------------------------------------------

ROTATED = ("Quarterly report\nRevenue rose in the north\n"
           "Costs fell in the south\nOutlook remains steady")


def _sideways_lines(font: str) -> list[str]:
    # Text runs up the page; each following line sits further right.
    return [text_at(font, 14, 72 + 24 * i, 72, literal(line), "0 1 -1 0")
            for i, line in enumerate(ROTATED.split("\n"))]


@case("rotated-page-90", "rotation", "Landscape page made with /Rotate 90", "spec", ROTATED,
      "Text is drawn sideways and /Rotate 90 turns it upright. Extractors that ignore "
      "/Rotate see a page of vertical text, and may emit one letter per line.")
def _rotated_page() -> bytes:
    pdf = PDF()
    font = pdf.helvetica()
    return _finish(pdf, _sideways_lines(font), rotate=90)


@case("rotated-text-90", "rotation", "Sideways text on an unrotated page", "heuristic", ROTATED,
      "The same drawing without /Rotate, as in a landscape table on a portrait page. Line "
      "grouping has to use the text direction, not the page axes.")
def _rotated_text() -> bytes:
    pdf = PDF()
    font = pdf.helvetica()
    return _finish(pdf, _sideways_lines(font))


# -- layout ----------------------------------------------------------------

LEFT = ["Bees leave the hive at", "first light and return", "with pollen on their",
        "legs. Each trip visits", "a single kind of bloom."]
RIGHT = ["Honey is stored in wax", "cells until the water", "has gone. Workers fan",
         "their wings to speed", "the drying along."]


@case("two-columns", "layout", "Two columns painted row by row", "heuristic",
      "\n".join(LEFT + RIGHT),
      "The content stream alternates left and right lines on shared baselines, so both stream "
      "order and top-to-bottom sorting interleave the columns. The gutter must be detected.")
def _two_columns() -> bytes:
    pdf = PDF()
    font = pdf.helvetica()
    operators = []
    for i, (left, right) in enumerate(zip(LEFT, RIGHT)):
        operators.append(text_at(font, 12, 72, 760 - 16 * i, literal(left)))
        operators.append(text_at(font, 12, 320, 760 - 16 * i, literal(right)))
    return _finish(pdf, operators)


SPACES = "Words are separated by gaps and not by space characters"


@case("spaces-from-gaps", "layout", "Word spaces exist only as TJ offsets", "heuristic", SPACES,
      "No space character is ever drawn; words are moved apart inside a TJ array, which also "
      "holds small kerning moves that must not become spaces.")
def _spaces_from_gaps() -> bytes:
    pdf = PDF()
    font = pdf.helvetica()
    items = []
    for word in SPACES.split():
        if len(word) > 3:
            items.append(f"{literal(word[:2])} -30 {literal(word[2:])}")
        else:
            items.append(literal(word))
    return _finish(pdf, [text_at(font, 14, 72, 760, "[" + " -278 ".join(items) + "]")])


# -- right to left ---------------------------------------------------------

def _paint_rtl(clusters: list[str], ltr_runs: tuple[str, ...] = ()) -> bytes:
    """Paint one line in visual (left-to-right) glyph order, flush right.

    `clusters` is in logical order, one entry per glyph. Entries in `ltr_runs`
    are digit or Latin runs, which keep their own left-to-right order.
    """
    pdf = PDF()
    font, gids, visual = SynthFont("Rtl"), {}, []

    def glyph(text: str) -> int:
        if text not in gids:
            gids[text] = font.latin(text) if text.isascii() else font.box(
                text, 300 if text == "ا" else 600)
        return gids[text]

    for cluster in reversed(clusters):
        visual += [glyph(c) for c in cluster] if cluster in ltr_runs else [glyph(cluster)]
    name = font.embed_composite(pdf)
    x = PAGE_W - 72 - font.width(visual, 14)
    return _finish(pdf, [text_at(name, 14, round(x, 2), 760, hex_codes(visual))])


HEBREW = "שלום עולם טוב"


@case("rtl-hebrew", "rtl", "Hebrew painted in visual order", "heuristic", HEBREW,
      "Glyphs are painted left to right, so the stream holds the line backwards. Output has to "
      "be in logical (reading) order.")
def _hebrew() -> bytes:
    return _paint_rtl(list(HEBREW))


BIDI = "מחיר 250 היום PDF חדש"


@case("rtl-mixed-digits", "rtl", "Hebrew line with a number and a Latin word", "heuristic", BIDI,
      "Hebrew must be reversed into logical order while 250 and PDF must not be. Reversing "
      "the whole line gives 052 and FDP.")
def _bidi() -> bytes:
    clusters = []
    for i, word in enumerate(BIDI.split()):
        clusters += ([" "] if i else []) + ([word] if word.isascii() else list(word))
    return _paint_rtl(clusters, ("250", "PDF"))


# Lam followed by alef always joins into one glyph; alef followed by lam never does.
ARABIC = ["ا", "ل", "س", "لا", "م", " ", "و", "ا", "ل", "ك", "ت", "ا", "ب"]


@case("rtl-arabic-lam-alef", "rtl", "Arabic with a lam-alef ligature glyph", "heuristic",
      "".join(ARABIC),
      "The lam-alef glyph maps to two characters already in logical order. Reversing the line "
      "character by character, rather than glyph by glyph, swaps them.")
def _arabic() -> bytes:
    return _paint_rtl(ARABIC)


# -- Devanagari ------------------------------------------------------------

# Glyphs in painting order as (text, advance). Advance 0 is a mark above.
Shaped = list[tuple[str, int]]


def _paint_devanagari(words: list[tuple[str, Shaped]], actual_text: bool = False) -> bytes:
    pdf = PDF()
    font, gids = SynthFont("Deva"), {}
    space = font.latin(" ")
    for _, shaped in words:
        for text, advance in shaped:
            if text not in gids:
                gids[text] = font.box(text, advance)
    name = font.embed_composite(pdf)
    parts = [f"BT /{name} 16 Tf 1 0 0 1 72 760 Tm"]
    for i, (logical, shaped) in enumerate(words):
        if i:
            parts.append(f"{hex_codes([space])} Tj")
        show = f"{hex_codes([gids[text] for text, _ in shaped])} Tj"
        if actual_text:
            utf16 = ("﻿" + logical).encode("utf-16-be").hex().upper()
            show = f"/Span << /ActualText <{utf16}> >> BDC {show} EMC"
        parts.append(show)
    parts.append("ET")
    return _finish(pdf, parts)


CONJUNCTS: list[tuple[str, Shaped]] = [
    ("क्षेत्र", [("क्ष", 700), ("े", 0), ("त्र", 600)]),
    ("ज्ञान", [("ज्ञ", 700), ("ा", 300), ("न", 600)]),
    ("पत्र", [("प", 600), ("त्र", 600)]),
]


@case("devanagari-conjuncts", "devanagari", "Conjunct glyphs map to three code points", "spec",
      " ".join(word for word, _ in CONJUNCTS),
      "Each of क्ष, त्र and ज्ञ is one glyph for consonant + virama + consonant. Losing the "
      "extra code points, or splitting at the zero-width vowel mark, corrupts the word.")
def _conjuncts() -> bytes:
    return _paint_devanagari(CONJUNCTS)


# The short-i vowel sign is typed after its consonant but painted before it.
PREBASE: list[tuple[str, Shaped]] = [
    ("हिन्दी", [("ि", 300), ("ह", 600), ("न्", 400), ("द", 600), ("ी", 300)]),
    ("किताब", [("ि", 300), ("क", 600), ("त", 600), ("ा", 300), ("ब", 600)]),
]


@case("devanagari-prebase-i", "devanagari", "Vowel sign i painted before its consonant",
      "heuristic", " ".join(word for word, _ in PREBASE),
      "The vowel sign in कि is painted to the left of क but stored after it. ToUnicode is "
      "correct for every glyph and the naive result is still wrong.")
def _prebase() -> bytes:
    return _paint_devanagari(PREBASE)


@case("devanagari-actualtext", "devanagari", "The same line, repaired with /ActualText", "spec",
      " ".join(word for word, _ in PREBASE),
      "Identical painting, but each word is wrapped in a /Span with /ActualText giving the "
      "right spelling. Passes only if the extractor honours /ActualText or reorders.")
def _actualtext() -> bytes:
    return _paint_devanagari(PREBASE, actual_text=True)


# -- astral characters -----------------------------------------------------

ASTRAL = "The set 𝒜 is not empty."


@case("tounicode-surrogate-pair", "unicode",
      "One glyph maps to a character outside the Basic Multilingual Plane", "spec", ASTRAL,
      "U+1D49C is written in ToUnicode as the UTF-16BE surrogate pair D835 DC9C. Extractors that "
      "decode two bytes at a time return two broken halves instead of the character.")
def _surrogate_pair() -> bytes:
    pdf = PDF()
    font = SynthFont("Astral")
    gids = [font.box(c, 600) if ord(c) > 0xFFFF else font.latin(c) for c in ASTRAL]
    name = font.embed_composite(pdf)
    return _finish(pdf, [text_at(name, 14, 72, 760, hex_codes(gids))])


BY_ID = {c.id: c for c in CASES}
