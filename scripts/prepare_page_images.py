"""Make page pictures of a manual, so technicians can tap a reference and see the real page.

For every page this writes a picture (<name>.pages/p0001.jpg ...) and, in <name>.lines.json,
where each line of text sits on the page. The app uses the line positions to highlight the
lines that match the AI's step. Run once per manual, English and Bangla:

    python scripts/prepare_page_images.py manuals/smile3000/Smile3000-User-Manual-EN.pdf
    python scripts/prepare_page_images.py manuals/smile3000/Smile3000-User-Manual-BN.pdf

A Bangla translation of a manual is linked to the English one in equipment.json, for example:
    "bangla_manual": {"Smile3000-User-Manual-EN.pdf": "Smile3000-User-Manual-BN.pdf"}
Its pages must match the English pages one to one (page 182 = page 182).
Needs the free poppler tools (pdftoppm, pdftotext), like prepare_manual.py.
"""

import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

DPI = 150  # sharp enough to read small table text on a phone, about 100 KB per page in grey


def page_lines(pdf):
    """[[ [x0, y0, x1, y1, text], ... ] per page], positions as fractions of the page size."""
    out = subprocess.run(["pdftotext", "-bbox-layout", str(pdf), "-"],
                         capture_output=True, text=True, check=True).stdout
    pages = []
    for page in re.finditer(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', out, re.S):
        w, h, body = float(page.group(1)), float(page.group(2)), page.group(3)
        lines = []
        for ln in re.finditer(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</line>',
                              body, re.S):
            words = re.findall(r"<word[^>]*>(.*?)</word>", ln.group(5), re.S)
            text = html.unescape(" ".join(words)).strip()
            if text:
                x0, y0, x1, y1 = (float(ln.group(i)) for i in range(1, 5))
                lines.append([round(x0 / w, 4), round(y0 / h, 4), round(x1 / w, 4), round(y1 / h, 4), text])
        pages.append(lines)
    return pages


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python scripts/prepare_page_images.py manuals/<equipment-id>/<manual>.pdf")
    if not (shutil.which("pdftoppm") and shutil.which("pdftotext")):
        sys.exit("poppler is not installed (Linux: poppler-utils, Mac: brew install poppler).")
    pdf = Path(sys.argv[1])
    folder = pdf.with_suffix(".pages")
    folder.mkdir(exist_ok=True)
    # Grey JPEG pictures, named p-001.jpg (pdftoppm numbers them itself); renamed below.
    subprocess.run(["pdftoppm", "-jpeg", "-jpegopt", "quality=70", "-gray", "-r", str(DPI),
                    str(pdf), str(folder / "p")], check=True)
    for f in folder.glob("p-*.jpg"):
        f.rename(folder / f"p{int(f.stem.split('-')[1]):04d}.jpg")
    lines = page_lines(pdf)
    pdf.with_suffix(".lines.json").write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
    size = sum(f.stat().st_size for f in folder.glob("*.jpg")) / 1e6
    print(f"{pdf.name}: {len(lines)} pages, pictures {size:.0f} MB in {folder.name}/")


if __name__ == "__main__":
    main()
