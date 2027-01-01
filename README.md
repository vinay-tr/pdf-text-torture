# pdf-text-torture

Sixteen tiny PDFs that break text extractors, the exact text each one should give, and a runner that tests any extractor command against them.

For people who maintain a PDF text extractor, or who choose one for search, RAG or data entry and want to know how it fails before their documents do.

```console
$ python3 -m pdf_text_torture run --case two-columns --case devanagari-prebase-i \
    --case tounicode-missing-opaque --case ligature-tounicode -- pdftotext {pdf} -
FAIL  devanagari-prebase-i         heuristic   character order (83% similar)
        expected: हिन्दी किताब
        got:      िहन्दी िकताब
        first difference at character 0: expected U+0939 DEVANAGARI LETTER HA, got U+093F DEVANAGARI VOWEL SIGN I
PASS  ligature-tounicode           spec
FAIL  tounicode-missing-opaque     impossible  invented text
        expected: no letters or digits (the file does not say what they are)
        got:      ,QYRLFH\x03WRWDO\x03\x17\x15\x18\x13\x03GXH\x03)ULGD\
PASS  two-columns                  heuristic

2/4 passed
```

## Install and run

Python 3.10 or newer. No dependencies.

```sh
git clone https://github.com/vinay-tr/pdf-text-torture
cd pdf-text-torture
python3 -m pdf_text_torture run -- python3 examples/naive.py {pdf}
```

`examples/naive.py` is a deliberately bad extractor, so that command works on any machine and reports 4/16. Replace everything after `--` with your own command.

Optional: `pip install .` adds a `pdf-text-torture` command that does the same as `python3 -m pdf_text_torture`.

`python3 -m pdf_text_torture list` prints the cases; add `--json` for machine-readable output (id, category, title, recovery, expected, why).

Run the tests:

```sh
python3 -m unittest discover -s tests -t .
```

## Examples

**Test a command-line tool.** `{pdf}` becomes the file path. If the tool writes a file instead of stdout, use `{out}`:

```sh
python3 -m pdf_text_torture run -- pdftotext {pdf} {out}
```

**Test a library.** Wrap it in a few lines that print the text. Wrappers for [pypdf](examples/pypdf_text.py), [pdfminer.six](examples/pdfminer_text.py) and [unpdf](examples/unpdf_text.mjs) are included:

```sh
pip install pypdf
python3 -m pdf_text_torture run -- python3 examples/pypdf_text.py {pdf}
```

**Catch regressions in CI.** Name the failures you accept today. The run exits 0 until something else breaks, and tells you when an accepted case starts passing:

```sh
python3 -m pdf_text_torture run --quiet --allow devanagari-prebase-i --allow two-columns -- your-extractor {pdf}
```

**Use only the files.** [`corpus/`](corpus) holds every PDF with a JSON file beside it, so a test suite in any language can read them:

```json
{
  "id": "ligature-tounicode",
  "pdf": "ligature-tounicode.pdf",
  "recovery": "spec",
  "expected": "The office staff filed five efficient workflow offers"
}
```

(Shortened. The real files also have `schema`, `sha256`, `category`, `title` and `why`.) You can put your own PDF and JSON pairs in a directory and pass `--corpus DIR`.

## The cases

`recovery` says how fair the test is. **spec**: the PDF contains the answer where ISO 32000 says to look. **heuristic**: the extractor has to infer something. **impossible**: the PDF does not say what the text is, and passing means not making it up.

| Case | Recovery | What goes wrong |
|---|---|---|
| `baseline-latin` | spec | Nothing. If this fails, fix your command |
| `ligature-tounicode` | spec | One glyph stands for `ffi`; letters get dropped |
| `ligature-presentation-forms` | spec | Text contains U+FB03, so searching for "office" misses |
| `ligature-glyph-names` | heuristic | The only clue is a glyph name such as `f_f_i` |
| `tounicode-missing-cmap` | heuristic | No ToUnicode, but the embedded font can be inverted |
| `tounicode-missing-opaque` | impossible | No clue at all; many tools print shifted garbage |
| `rotated-page-90` | spec | `/Rotate 90` is ignored |
| `rotated-text-90` | heuristic | Sideways lines on an upright page |
| `two-columns` | heuristic | Columns are read straight across |
| `spaces-from-gaps` | heuristic | Words are separated by movement, not by spaces |
| `rtl-hebrew` | heuristic | The line comes out backwards |
| `rtl-mixed-digits` | heuristic | 250 becomes 052, or spaces around it move |
| `rtl-arabic-lam-alef` | heuristic | The two letters inside the ligature get swapped |
| `devanagari-conjuncts` | spec | One glyph stands for three code points |
| `devanagari-prebase-i` | heuristic | कि comes out as िक |
| `devanagari-actualtext` | spec | The same line with `/ActualText` giving the right spelling |

### What seven extractors did

Run on 2026-12-25 on Linux, default settings, plain text output. "compat" is a pass that needed NFKC folding. This is a record of specific versions, not a ranking: sixteen hand-picked traps say nothing about how a tool does on your documents.

| Case | pdftotext 24.02.0 | pypdfium2 5.16.0 | pdfminer.six 20260107 | pdfplumber 0.11.11 | PyMuPDF 2.3 | pypdf 7.4.2 | unpdf 3.1.0 |
|---|---|---|---|---|---|---|---|
| baseline-latin | pass | pass | pass | pass | pass | pass | pass |
| devanagari-actualtext | pass | pass | **character order** | **character order** | **wrong characters** | **character order** | **character order** |
| devanagari-conjuncts | pass | pass | pass | pass | pass | pass | pass |
| devanagari-prebase-i | **character order** | **character order** | **character order** | **character order** | **character order** | **character order** | **character order** |
| ligature-glyph-names | pass | **raw glyph codes** | compat | pass | compat | compat | pass |
| ligature-presentation-forms | compat | pass | compat | pass | compat | compat | pass |
| ligature-tounicode | pass | pass | pass | pass | pass | pass | pass |
| rotated-page-90 | pass | pass | pass | pass | pass | pass | pass |
| rotated-text-90 | **word order** | pass | **character order** | **character order** | pass | pass | pass |
| rtl-arabic-lam-alef | **character order** | **character order** | **character order** | **character order** | **character order** | pass | **character order** |
| rtl-hebrew | pass | pass | **reversed line** | **reversed line** | pass | pass | pass |
| rtl-mixed-digits | **word spacing** | pass | **character order** | **character order** | **character order** | **character order** | pass |
| spaces-from-gaps | pass | pass | pass | pass | pass | pass | pass |
| tounicode-missing-cmap | **raw glyph codes** | **raw glyph codes** | pass | pass | **raw glyph codes** | **raw glyph codes** | **raw glyph codes** |
| tounicode-missing-opaque | **invented text** | **invented text** | pass | pass | **invented text** | **invented text** | **invented text** |
| two-columns | pass | **word order** | pass | **word order** | **word order** | **word order** | **word order** |
| **Passed** | 10/16 | 10/16 | 10/16 | 9/16 | 9/16 | 10/16 | 10/16 |

## How this differs

- **[pdfhell](https://github.com/multivon-ai/pdfhell)** also generates PDFs with known answers, but it asks AI models questions about them. It tests reading comprehension and needs a model; this tests the text layer and needs a command.
- **[KillerPDF-Corpus](https://github.com/SteveTheKiller/KillerPDF-Corpus)** and the PDF Association's **[Stressful PDF Corpus](https://pdfa.org/stressful-pdf-corpus)** collect thousands of difficult files. They test whether software survives a file, not whether its text is right.
- **[DocFailBench](https://github.com/Travor278/DocFailBench)** and **[pdf-text-extraction-benchmark](https://github.com/ckorzen/pdf-text-extraction-benchmark)** score extraction from whole, realistic documents. Use them to choose a tool. Use this to find out which mechanism is broken.

Each PDF here isolates one mechanism, is under 8 KB, and is uncompressed, so you can open it in a text editor and see the cause.

## Gotchas

- **Do not judge OCR or vision models with this.** Latin text is legible, but Hebrew, Arabic and Devanagari are drawn as placeholder boxes. Only their text layer is realistic.
- **Whitespace differences are forgiven.** Runs of spaces and line breaks count as one space, and direction marks are ignored. Missing or extra spaces between words still fail. Lost line breaks do not.
- **Markdown output will fail.** Ask your tool for plain text.
- **"compat" passes by default.** Use `--strict` if `ﬃ` in place of `ffi` should fail.
- **Silence passes `tounicode-missing-opaque`.** That is intended, and it is why 4/16 is a poor score. Check that `baseline-latin` passes first.
- **`check` is not a PDF validator.** It verifies the files this project writes. Use qpdf for others.
- **Your command runs directly, without a shell.** Pipes need `sh -c '...'`.

## Contributing

New cases are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). MIT licensed.
