"""Prepare a PDF manual for the app: page-by-page text plus its table of contents.

Why: the app does NOT send the whole manual to the AI (too expensive). The AI gets the table of
contents, searches the pages with keywords, and reads only the few pages it needs. This script
makes the searchable text once, so the app itself needs no PDF tools.
What is lost: drawings and wiring diagrams (ask technicians to send a photo of those).

Usage (run once per manual, after copying the PDF into its manuals/<equipment-id>/ folder):
    python scripts/prepare_manual.py manuals/smile3000/Smile3000-User-Manual-EN.pdf

This writes <name>.manual.json next to the PDF. Restart the app afterwards.
Needs the free `pdftotext` tool (Linux: package poppler-utils; Mac: `brew install poppler`).
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def page_count(pdf):
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    return int(re.search(r"^Pages:\s+(\d+)", out, re.M).group(1))


def page_text(pdf, n):
    # -layout keeps table columns lined up. Keep the spaces inside lines: in tables the column
    # position is the only thing that says whether a wrapped line is a "possible cause" or a
    # "solution". Only trim line ends and long runs of empty lines.
    out = subprocess.run(["pdftotext", "-layout", "-f", str(n), "-l", str(n), str(pdf), "-"],
                         capture_output=True, text=True, check=True).stdout
    lines = [ln.rstrip() for ln in out.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")


def table_of_contents(pages):
    """Lines like 'Chapter 8 Troubleshooting ........ 182' from the first pages."""
    toc = []
    for text in pages[:15]:
        for line in text.splitlines():
            m = re.match(r"^\s*(.+?)\s*(?:\.{4,}|…{2,})\s*(\d+)\s*$", line)
            if m:
                toc.append({"title": m.group(1).strip(), "page": int(m.group(2))})
    return toc


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python scripts/prepare_manual.py manuals/<equipment-id>/<manual>.pdf")
    if not (shutil.which("pdftotext") and shutil.which("pdfinfo")):
        sys.exit("pdftotext is not installed (Linux: poppler-utils, Mac: brew install poppler).")
    pdf = Path(sys.argv[1])
    total = page_count(pdf)
    pages = [page_text(pdf, n) for n in range(1, total + 1)]
    empty = sum(1 for p in pages if not p.strip())
    toc = table_of_contents(pages)
    out = pdf.with_suffix(".manual.json")
    out.write_text(json.dumps({"file": pdf.name, "pages": pages, "contents": toc},
                              ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"Wrote {out}: {total} pages, {empty} without text, {len(toc)} table-of-contents lines.")
    if empty > total // 10:
        print("WARNING: many pages have no text. The PDF may be scanned; ask the AI coding assistant for help.")
    if not toc:
        print("Note: no table of contents found. Search still works; the AI just has no map.")


if __name__ == "__main__":
    main()
