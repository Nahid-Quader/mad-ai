"""Keep a module's manuals up to date (version 3 plan, decision 1: the "Mother AI" as a script).

What it does, for every document in modules/<module>/sources.json:
  1. download it when it is new, or (with --check) when the file on the site has changed;
     only public documents: a login page or anything that is not a PDF is reported, never
     worked around ("download by hand" with a free account, docs/GENERATOR_MANUALS.md);
  2. put it in its own folder in manuals/ with its equipment.json (which records it fits);
  3. prepare it: page text (prepare_manual.py, no AI), the alarm / fault list when the source
     names its pages (extract_fault_codes.py, a few US cents with Haiku), page pictures;
  4. at the end, list the open "missing information" from cases (/admin/gaps): what to look
     for next.
A person still checks new fault lists on /admin/faults. Restart the app afterwards.

Usage (from the mad-ai folder):
    python scripts/update_knowledge.py generator            # add new documents
    python scripts/update_knowledge.py generator --check    # also look for changed files
    python scripts/update_knowledge.py generator --dry-run  # only show what would happen

sources.json, one entry per document (edit freely):
    {"folder": "gen-avr-leroy-somer-r250", "url": "https://...pdf", "file": "R250.pdf",
     "equipment": {...the folder's equipment.json...}, "fault_pages": "9-9"}
An engine manual can also give "maintenance_pages": "52-53" and "maintenance": {"id", "title",
"match"}: its schedule is copied by extract_maintenance.py (M6).
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config  # noqa: E402

PY = sys.executable
AGENT = "MAD-AI-manual-update/1.0"  # a plain client name (no personal details)


def head_info(url):
    """(size, etag or last-modified) of the file on the site, or (None, None)."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.headers.get("Content-Length"), r.headers.get("ETag") or r.headers.get("Last-Modified")
    except Exception:  # noqa: BLE001: some sites refuse HEAD; the download decides then
        return None, None


def download(url, dest):
    """Download to a temporary file; keep it only when it really is a PDF. Returns an error text
    (for a login page, a refused download, ...) or ""."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=120) as r, tempfile.NamedTemporaryFile(delete=False) as tmp:
            shutil.copyfileobj(r, tmp)
            tmp_path = Path(tmp.name)
    except Exception as e:  # noqa: BLE001
        return f"download failed ({e}); if the site needs a login, download it by hand"
    with open(tmp_path, "rb") as f:
        if f.read(5) != b"%PDF-":
            tmp_path.unlink()
            return "not a PDF (probably a login or error page): download it by hand with an account"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(tmp_path), dest)
    return ""


def run(args, dry):
    print("   $", " ".join(str(a) for a in args))
    if dry:
        return True
    r = subprocess.run(args, cwd=ROOT)
    return r.returncode == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("module")
    parser.add_argument("--check", action="store_true", help="look for changed files on the sites")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-images", action="store_true", help="skip the page pictures")
    args = parser.parse_args()

    sources_file = ROOT / "modules" / args.module / "sources.json"
    sources = json.loads(sources_file.read_text(encoding="utf-8")).get("documents", [])
    changed, problems = [], []
    for s in sources:
        folder = config.MANUALS_DIR / s["folder"]
        pdf = folder / s["file"]
        stamp_file = folder / ".source.json"  # what was downloaded, to notice a changed file
        stamp = json.loads(stamp_file.read_text()) if stamp_file.exists() else {}
        new = not pdf.exists()
        if not new and not args.check:
            print(f"= {s['folder']}: present")
            continue
        size, tag = head_info(s["url"])
        if not new and (size, tag) == (stamp.get("size"), stamp.get("tag")) and (size or tag):
            print(f"= {s['folder']}: unchanged on the site")
            continue
        print(f"{'+ new' if new else '~ changed?'} {s['folder']}: {s['url']}")
        if args.dry_run:
            continue
        old = pdf.with_suffix(".previous.pdf")
        if pdf.exists():
            shutil.copy2(pdf, old)  # the earlier edition is kept until a person compares them
        err = download(s["url"], pdf)
        if err:
            problems.append(f"{s['folder']}: {err}")
            print(f"   ! {err}")
            continue
        stamp_file.write_text(json.dumps({"url": s["url"], "size": size, "tag": tag,
                                          "checked": time.strftime("%Y-%m-%d")}) + "\n")
        if old.exists() and old.read_bytes() == pdf.read_bytes():
            old.unlink()
            print("   same file as before: nothing to do")
            continue
        meta = folder / "equipment.json"
        if not meta.exists() and s.get("equipment"):
            meta.write_text(json.dumps(dict(s["equipment"], module=args.module), ensure_ascii=False,
                                       indent=2) + "\n", encoding="utf-8")
        manual_json = pdf.with_name(pdf.stem + ".manual.json")
        ok = run([PY, "scripts/prepare_manual.py", pdf], args.dry_run)
        if ok and s.get("fault_pages"):
            ok = run([PY, "scripts/extract_fault_codes.py", manual_json, "--pages", s["fault_pages"], "--force"],
                     args.dry_run)
        if ok and s.get("maintenance_pages") and s.get("maintenance"):  # M6: the maker's schedule
            m = s["maintenance"]
            cmd = [PY, "scripts/extract_maintenance.py", manual_json, "--pages", s["maintenance_pages"],
                   "--id", m["id"], "--title", m["title"], "--force"]
            for alt in m.get("match", []):
                cmd += ["--match", ",".join(f"{k}={v}" for k, v in alt.items())]
            ok = run(cmd, args.dry_run)
        if ok and not args.no_images:
            run([PY, "scripts/prepare_page_images.py", pdf], args.dry_run)
        changed.append(s["folder"] + (" (new edition: compare with the .previous.pdf)" if old.exists() else ""))

    print()
    print(f"Updated: {', '.join(changed) or 'nothing'}")
    for p in problems:
        print(f"Needs a person: {p}")
    try:  # what cases were missing: the next documents to look for
        from app import db
        gaps = db.list_knowledge_gaps(module=args.module, status="open")
        if gaps:
            print(f"\nOpen missing information from cases ({len(gaps)}), newest first:")
            for g in gaps[:20]:
                print(f"  - {g['equipment']}: {g['item']}")
    except Exception as e:  # noqa: BLE001: the list is a help, not a must
        print(f"(could not read the missing information list: {e})")
    if changed:
        print("\nCheck new fault lists on /admin/faults, then restart the app.")


if __name__ == "__main__":
    main()
