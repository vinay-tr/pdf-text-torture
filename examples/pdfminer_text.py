"""Run with: pdf-text-torture run -- python3 examples/pdfminer_text.py {pdf}"""

import sys

from pdfminer.high_level import extract_text

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
print(extract_text(sys.argv[1]))
