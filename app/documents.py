"""Read a document an admin uploaded (PDF, Word, photos of pages) into the app's manual files:

    <name>.manual.json   the text page by page, table columns kept by spacing, and the contents list
    <name>.lines.json    where each piece of text sits on the page (to highlight it)
    <name>.pages/        a picture of every page

The same files scripts/prepare_manual.py and prepare_page_images.py make, but without the poppler
programs: only the packages of requirements.txt, so it works on the client's Windows laptop.
"""

import ctypes
import difflib
import io
import json
import re
import statistics
import threading
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image, ImageOps

MAX_PAGES = 1500
DPI = 150
SCANNED_BELOW = 25  # a page with fewer letters than this is a picture (or empty)
WORD_PAGE = 3000    # a Word file has no pages: parts of about this many characters

_JOINED = {0xFB00: "ff", 0xFB01: "fi", 0xFB02: "fl", 0xFB03: "ffi", 0xFB04: "ffl"}  # letters printed as one sign
_pdfium = threading.Lock()  # pdfium may only be used by one thread at a time


class DocumentError(Exception):
    """key: what is wrong, in one word; app/manual_admin.py has the sentence for the admin."""


def _turn(letters):
    """How the text of a page runs as the page is seen: 0 upright, 90 upwards, 270 downwards, 180 upside down."""
    count = dict.fromkeys((0, 90, 180, 270), 0)
    for a, b in zip(letters, letters[1:]):
        if a and b:
            dx, dy = b[0] + b[2] - a[0] - a[2], b[1] + b[3] - a[1] - a[3]
            count[(0 if dx > 0 else 180) if abs(dx) >= abs(dy) else 90 if dy < 0 else 270] += 1
    return max(count, key=count.get)


def _turned(box, turn, width, height):
    """A place on the page as it is seen -> on the page with upright text."""
    x0, y0, x1, y1 = box[:4]
    return {0: (x0, y0, x1, y1), 90: (height - y1, x0, height - y0, x1), 180: (width - x1, height - y1, width - x0, height - y0),
            270: (y0, width - x1, y1, width - x0)}[turn]


def _words(page):
    """([(x0, y0, x1, y1, word)], turn): in points from the top left corner of the page, turned so that
    its text is upright (a wide table is often printed sideways)."""
    textpage = page.get_textpage()
    try:
        n = raw.FPDFText_CountChars(textpage)
        width, height = page.get_size()
        # Page coordinates -> the page as it is seen (turned pages, cut margins): three points tell it.
        scale, x, y = 100, ctypes.c_int(), ctypes.c_int()

        def seen(px, py):
            raw.FPDF_PageToDevice(page, 0, 0, round(width * scale), round(height * scale), 0, px, py, x, y)
            return x.value / scale, y.value / scale
        (ox, oy), (ax, ay), (bx, by) = seen(0, 0), seen(1000, 0), seen(0, 1000)
        ax, ay, bx, by = (ax - ox) / 1000, (ay - oy) / 1000, (bx - ox) / 1000, (by - oy) / 1000
        left, right, bottom, top = (ctypes.c_double() for _ in range(4))
        loose = raw.FS_RECTF()
        letters = []  # (x0, y0, x1, y1, letter); between words None, or "" where pdfium only guesses a space
        for i in range(n):
            code = raw.FPDFText_GetUnicode(textpage, i)
            ch = chr(code) if code else ""
            if not ch.strip() or ch in "\ufffe\ufffd" or not raw.FPDFText_GetCharBox(textpage, i, left, right, bottom, top):
                letters.append("" if raw.FPDFText_IsGenerated(textpage, i) == 1 else None)
                continue
            # The room the letter takes, not only its ink: a thin "1" in a large title is no gap.
            if raw.FPDFText_GetLooseCharBox(textpage, i, loose) and loose.right - loose.left < 4 * (right.value - left.value) + 40:
                left.value, right.value = min(left.value, loose.left), max(right.value, loose.right)
            corners = [(ox + ax * px + bx * py, oy + ay * px + by * py)
                       for px in (left.value, right.value) for py in (bottom.value, top.value)]
            letters.append((min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners), max(c[1] for c in corners), ch))
        turn = _turn(letters)
        words, now, guess, start = [], None, False, 0
        for letter in letters:
            if not letter:
                now, guess = (None if letter is None else now), True
                continue
            x0, y0, x1, y1 = _turned(letter, turn, width, height)
            ch = letter[4]
            high = now[3] - now[1] if now else 0
            room = 0.15 * high if guess else max(2.0, 0.25 * high)  # titles with wide letters: "H igh" is "High"
            guess = False
            if now and x0 > start - 1 and x0 - now[2] < room and y0 < now[3] + 1 and y1 > now[1] - 1:
                now[1], now[2], now[3] = min(now[1], y0), max(now[2], x1), max(now[3], y1)
                now[4] += ch
            else:
                now = [x0, y0, x1, y1, ch]
                words.append(now)
            start = x0  # the letters of a joined sign ("fi") have the same place
        for w in words:  # pdfium gives rare signs (mathematics) in two halves
            w[4] = w[4].encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore").translate(_JOINED)
        return _joined([w for w in words if w[4]]), turn
    finally:
        textpage.close()


def _rows(words):
    """The words of one printed line together, top to bottom."""
    rows = []
    for w in sorted(words, key=lambda w: (w[1] + w[3]) / 2):
        middle, size = (w[1] + w[3]) / 2, max(w[3] - w[1], 4)
        # Small signs (., -) are lower or thinner than letters: compare with the row's whole height.
        if rows and rows[-1]["y0"] - 1 <= middle <= rows[-1]["y1"] + 1 and middle - rows[-1]["mid"] < 0.6 * max(size, rows[-1]["size"]):
            r = rows[-1]
            r["words"].append(w)
            r["y0"], r["y1"], r["size"] = min(r["y0"], w[1]), max(r["y1"], w[3]), max(r["size"], size)
            r["mid"] = statistics.fmean((v[1] + v[3]) / 2 for v in r["words"])
        else:
            rows.append({"words": [w], "y0": w[1], "y1": w[3], "mid": middle, "size": size})
    for r in rows:
        r["words"].sort(key=lambda w: w[0])
    return rows


def _joined(words):
    """Pieces that touch are one word: some PDFs draw the letters of a number in a mixed order."""
    out = []
    for r in _rows(words):
        first = True
        for w in r["words"]:
            if not first and -1 < w[0] - out[-1][2] < 0.12 * (w[3] - w[1]) and min(w[3], out[-1][3]) - max(w[1], out[-1][1]) > 0.6 * (w[3] - w[1]):
                last = out[-1]
                last[1], last[2], last[3], last[4] = min(last[1], w[1]), max(last[2], w[2]), max(last[3], w[3]), last[4] + w[4]
            else:
                out.append(w)
            first = False
    return out


def _layout(words, width, height, borders=()):
    """(text with the columns kept by spacing, [[x0, y0, x1, y1, text]] as parts of the page).
    borders: [(y, x0, x1)] printed lines, written as dashes where they are."""
    if not words:
        return "", []
    letter = statistics.median((w[2] - w[0]) / len(w[4]) for w in words if len(w[4]) > 1) if any(
        len(w[4]) > 1 for w in words) else 5
    letter = max(letter, 1.5)
    margin = min(w[0] for w in words)
    out, boxes, last, borders = [], [], None, sorted(borders)

    def draw(until):
        now = {}
        while borders and borders[0][0] < until:
            y, x0, x1 = borders.pop(0)
            line = now.setdefault(round(y / 2), [" "] * (round((width - margin) / letter) + 1))
            for i in range(max(0, round((x0 - margin) / letter)), min(len(line), round((x1 - margin) / letter))):
                line[i] = "-"
        out.extend("".join(line).rstrip() for line in now.values())
    for r in _rows(words):
        draw(r["mid"])
        if last and r["y0"] - last["y1"] > 1.2 * max(last["size"], 6):
            out.append("")
        line, part = "", None
        for w in r["words"]:
            column = round((w[0] - margin) / letter)
            gap = part and w[0] - part[2] < 2.2 * letter
            line += " " * (1 if gap else max(column - len(line), 2 if line else 0)) + w[4]
            if gap:
                part[1], part[2], part[3] = min(part[1], w[1]), max(part[2], w[2]), max(part[3], w[3])
                part[4] += " " + w[4]
            else:
                part = list(w)
                boxes.append(part)
        out.append(line.rstrip())
        last = r
    draw(height)
    return "\n".join(out), [[round(b[0] / width, 4), round(b[1] / height, 4), round(b[2] / width, 4),
                             round(b[3] / height, 4), b[4]] for b in boxes]


def _borders(picture):
    """The horizontal lines printed on a page picture: [(y, x0, x1)] as parts of the page. A strip of the
    picture 16 dots wide that is dark in one row, beside other such strips, is a line; text never is."""
    with Image.open(picture) as image:
        dark = image.convert("L").point(lambda v: 255 if v < 200 else 0)
        width, height = dark.size
        strips = max(1, width // 16)
        rows = dark.resize((strips, height), Image.Resampling.BOX).tobytes()
    found = []
    for y in range(height):
        row, x = rows[y * strips:(y + 1) * strips], 0
        while x < strips:
            start = x
            while x < strips and row[x] > 200:
                x += 1
            if x - start >= 4:
                found.append((y, start, x))
            x += 1
    lines = []
    for y, x0, x1 in found:
        # Neighbouring rows are one line; a dark area (a filled heading) grows thick and is no line.
        same = next((n for n in lines if y - n[1] <= 1 and x0 < n[3] and x1 > n[2]), None)
        if same:
            same[1], same[2], same[3] = y, min(same[2], x0), max(same[3], x1)
        else:
            lines.append([y, y, x0, x1])
    return [((a + b) / 2 / height, x0 / strips, x1 / strips) for a, b, x0, x1 in lines if b - a <= 6]


def with_borders(path, numbers):
    """{page: its text with the printed table lines as rows of dashes}. The lines tell which causes
    belong to which code; without them that is often a guess. Pages without a picture or places are left out."""
    path, out = Path(path), {}
    if not path.with_suffix(".lines.json").exists():
        return out
    texts = load_text(path)
    places = json.loads(path.with_suffix(".lines.json").read_text(encoding="utf-8"))
    for n in numbers:
        picture = path.with_suffix(".pages") / f"p{n:04d}.jpg"
        if not 1 <= n <= len(places) or not places[n - 1] or not picture.exists():
            continue
        long = [b for b in places[n - 1] if len(b[4]) > 5]
        if sum(b[3] - b[1] > b[2] - b[0] for b in long) > len(long) / 2:
            continue  # printed sideways: its text is right, but these places would give columns of letters
        lines = _borders(picture)
        if lines:
            width, height = 595, 842  # any size: only the proportions count
            words = [[b[0] * width, b[1] * height, b[2] * width, b[3] * height, b[4]] for b in places[n - 1]]
            text = _layout(words, width, height, [(y * height, a * width, b * width) for y, a, b in lines])[0]
            # The same for a page printed upside down.
            if difflib.SequenceMatcher(None, texts[n - 1].split(), text.replace("-" * 4, " ").split(), False).ratio() > 0.7:
                out[n] = text
    return out


def contents(pages):
    """The table of contents: lines like 'Chapter 8 Troubleshooting ........ 182' of the first pages."""
    toc = []
    for text in pages[:15]:
        for line in text.splitlines():
            m = re.match(r"^\s*(.+?)\s*(?:(?:\. ?){4,}|…{2,})\s*(\d+)\s*$", line)
            if m:
                toc.append({"title": " ".join(m.group(1).split()), "page": int(m.group(2))})
    return toc


def read_pdf(path, progress=lambda done, total: None, pictures=True):
    """Make the three files next to the PDF. Returns {"pages": n, "scanned": [page numbers]}."""
    path = Path(path)
    with _pdfium:
        try:
            pdf = pdfium.PdfDocument(path)
        except pdfium.PdfiumError as e:
            raise DocumentError("password" if "password" in str(e).lower() else "broken") from e
    texts, lines, scanned = [], [], []
    folder = path.with_suffix(".pages")
    try:
        total = len(pdf)
        if not total or total > MAX_PAGES:
            raise DocumentError("broken" if not total else "pages")
        folder.mkdir(exist_ok=True)
        for i in range(total):
            with _pdfium:  # one page at a time, so nothing else waits long
                page = pdf[i]
                width, height = page.get_size()
                words, turn = _words(page)
                wide, high = (height, width) if turn in (90, 270) else (width, height)
                text, boxes = _layout(words, wide, high)
                if turn:  # back to the page as it is seen, to highlight a line on its picture
                    boxes = [[round(v, 4) for v in _turned(b, 360 - turn if turn != 180 else 180, 1, 1)] + [b[4]] for b in boxes]
                if pictures:
                    size = min(DPI / 72, 2400 / max(width, height))  # a wall-size drawing must not fill the memory
                    image = page.render(scale=size, grayscale=True).to_pil()
                page.close()
            if pictures:
                image.convert("L").save(folder / f"p{i + 1:04d}.jpg", quality=70)
            texts.append(text)
            lines.append(boxes)
            if len(re.sub(r"\W", "", text)) < SCANNED_BELOW:
                scanned.append(i + 1)
            progress(i + 1, total)
    except pdfium.PdfiumError as e:
        raise DocumentError("broken") from e
    finally:
        with _pdfium:
            pdf.close()
    save_text(path, texts)
    path.with_suffix(".lines.json").write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
    return {"pages": len(texts), "scanned": scanned}


def save_text(path, pages):
    path = Path(path)
    path.with_suffix(".manual.json").write_text(json.dumps(
        {"file": path.name, "pages": pages, "contents": contents(pages)}, ensure_ascii=False, indent=0), encoding="utf-8")


def load_text(path):
    return json.loads(Path(path).with_suffix(".manual.json").read_text(encoding="utf-8"))["pages"]


def photos_to_pdf(photos, out):
    """Photos of pages (bytes) in their order -> one PDF, so everything after it is the same."""
    pages = []
    for data in photos:
        try:
            image = Image.open(io.BytesIO(data))
            if image.width * image.height > 80_000_000:
                raise DocumentError("photo")
            image = ImageOps.exif_transpose(image).convert("RGB")
        except DocumentError:
            raise
        except Exception as e:  # noqa: BLE001: Pillow has many kinds of errors for broken pictures
            raise DocumentError("photo") from e
        image.thumbnail((2200, 2200))
        pages.append(image)
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=200, quality=80)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def read_word(path):
    """A Word file (.docx): its text and tables in parts of about a page. Pictures are not read."""
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > 60_000_000:
                raise DocumentError("pages")
            body = ElementTree.fromstring(z.read("word/document.xml")).find(_W + "body")
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise DocumentError("broken") from e

    def text(node):
        return "".join(x.text or "" if x.tag == _W + "t" else "\t" if x.tag == _W + "tab" else "\n" if x.tag == _W + "br" else ""
                       for x in node.iter())
    parts = []
    for node in body if body is not None else []:
        if node.tag == _W + "p":
            parts.append(text(node))
        elif node.tag == _W + "tbl":
            for row in node.iter(_W + "tr"):
                parts.append("   |   ".join(" ".join(text(c).split()) for c in row.findall(_W + "tc")))
    pages, now = [], ""
    for p in parts:
        if now and len(now) + len(p) > WORD_PAGE:
            pages.append(now)
            now = ""
        now += p + "\n"
    pages += [now] if now.strip() else []
    if not pages:
        raise DocumentError("empty")
    if len(pages) > MAX_PAGES:
        raise DocumentError("pages")
    save_text(path, pages)
    return {"pages": len(pages), "scanned": []}
