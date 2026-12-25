"""Check the admin's manual upload and the websites page: free (fake AI answers), throw-away data folder.

Usage: .venv/bin/python scripts/test_manuals.py      (about 30 seconds; prints OK or what failed)
"""

import io
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

from test_accounts import ROOT, Phone, check, failed, with_server

HERE, DENIED = "/admin/manuals", (303, 401, 403)


def pdf(pages):
    """A small PDF: pages = lists of lines (an empty list = a page without text)."""
    parts = [b"<< /Type /Catalog /Pages 2 0 R >>",
             f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(pages)))}] >>".encode(),
             b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, lines in enumerate(pages):
        safe = [x.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for x in lines]
        text = "BT /F1 10 Tf 50 780 Td 16 TL " + " ".join(f"({x}) Tj T*" for x in safe) + " ET"
        parts.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>".encode())
        parts.append(f"<< /Length {len(text)} >>\nstream\n{text}\nendstream".encode())
    out, at = b"%PDF-1.4\n", []
    for n, p in enumerate(parts, 1):
        at.append(len(out))
        out += f"{n} 0 obj\n".encode() + p + b"\nendobj\n"
    start = len(out)
    return (out + f"xref\n0 {len(parts) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{x:010d} 00000 n \n".encode() for x in at)
            + f"trailer << /Size {len(parts) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())


def manual(model, codes, extra=()):
    return pdf([[f"{model} user manual", f"Model: {model}", "This controller is for the tests of the upload."], *extra,
                ["FAULT TABLE", "Code | Description | Cause | Solution", *codes], ["Appendix", "The word zebrafish is only on this page."]])


def send(who, files, module="lift"):
    """Upload like a browser: (status, page, id or "")."""
    border = uuid.uuid4().hex
    body = f'--{border}\r\nContent-Disposition: form-data; name="module"\r\n\r\n{module}\r\n'.encode()
    for name, data in files:
        body += f'--{border}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + data + b"\r\n"
    import urllib.error
    import urllib.request
    try:
        r = who.open(urllib.request.Request(who.base + HERE + "/add", data=body + f"--{border}--\r\n".encode(),
                                            headers={"Content-Type": f"multipart/form-data; boundary={border}"}), timeout=60)
    except urllib.error.HTTPError as e:
        r = e
    where = r.headers.get("Location") or ""
    return r.status, r.read().decode(), where.rsplit("/", 1)[-1]


def run(base, tmp, nobody):
    admin = Phone(base).english()
    admin.login(*(tmp / "first_admin_password.txt").read_text().split())
    admin("POST", "/api/password", {"email": "boss@example.com", "new": "admin-secret-1"})
    form = {"name": "Karim", "email": "karim@example.com", "role": "user"}
    word = re.search(r'class="pw">([^<]+)<', admin("POST", "/admin/users/add", form=form)[1].decode())
    karim = Phone(base).english()
    karim.login("karim@example.com", word.group(1))
    karim("POST", "/api/password", {"old": word.group(1), "new": "technician-1"})
    get = lambda path: admin("GET", path)[1].decode()
    post = lambda path, **form: admin("POST", path, form=form)
    state = lambda uid: json.loads((tmp / "manuals" / uid / "upload.json").read_text())
    database = lambda sql, *a: sqlite3.connect(tmp / "mad_ai.sqlite3").execute(sql, a).fetchall()
    equipment = lambda module="lift": {x["name"]: x["id"] for x in karim("GET", "/api/equipment?module=" + module)[1]}

    def wait(uid, *states):
        for _ in range(150):
            if state(uid)["state"] in states:
                break
            time.sleep(0.1)
        return state(uid)

    print("Upload")
    check("only admins", karim("GET", HERE)[0] in DENIED and send(karim, [("a.pdf", pdf([["x"]]))])[0] in DENIED and nobody("GET", HERE)[0] in DENIED and not (tmp / "manuals").exists())
    codes = ["E01 | Over current | Motor cable shorted | Replace the motor cable", "E02 | Door fault | Door contact dirty | Clean the door contact",
             "E03 | UNCLEAR reading | Encoder wire loose | Fasten the encoder wire"]
    first = manual("TX900", codes)
    status, _, uid = send(admin, [("TX900 manual (EN).pdf", first)])
    u = wait(uid, "check", "failed")
    check("a PDF is read to the check", status == 303 and u["state"] == "check" and u["pages"] == 3, u)
    check("page pictures and text are made", (tmp / "manuals" / uid / "TX900-manual-(EN).pages" / "p0002.jpg").exists() and u["file"] == "TX900-manual-(EN).pdf")
    page = get(f"{HERE}/{uid}")
    check("the summary: name, 2 ready, 1 unclear", all(x in page for x in ("Test controller TX900", "2 fault codes ready", "1 unclear", "invented")), page)
    check("nobody uses it before the check", "Test controller TX900" not in equipment() and not database("SELECT 1 FROM knowledge WHERE equipment_id = ?", uid))
    check("the same file is not taken twice", "already has this file" in send(admin, [("copy.pdf", first)])[1])
    for name, data, says in [("x.exe", b"MZ123", "cannot be read"), ("old.doc", b"\xd0\xcf\x11\xe0123", "Save it as a PDF"), ("bad.pdf", b"%PDF-1.4 nothing", None)]:
        _, page, other = send(admin, [(name, data)])
        if says:
            check(f"{name} is refused", says in page, page[:200])
        else:
            check("a damaged PDF is explained", wait(other, "failed")["state"] == "failed" and "may be damaged" in get(f"{HERE}/{other}"))
            post(f"{HERE}/{other}/delete")
            check("and can be deleted", not (tmp / "manuals" / other).exists())
    check("two PDFs at once are refused", "One document at a time" in send(admin, [("a.pdf", first), ("b.pdf", first)])[1])

    print("Use it")
    post(f"{HERE}/{uid}/use", name="Test TX900", brand="Testmaker", model="TX900", role="new")
    check("in the technicians' list without a restart", equipment().get("Test TX900") == uid, equipment())
    rows = {r[0] for r in database("SELECT problem FROM knowledge WHERE equipment_id = ?", uid)}
    check("the causes are in the knowledge, the unclear one is not", any("Motor cable shorted" in r for r in rows) and not any("Encoder" in r for r in rows), rows)
    case = karim("POST", "/api/cases", {"equipment_id": uid, "site": "Test house", "language": "en"})[1]["case_id"]
    check("a case with it can start", bool(case))
    check("technicians see its pages", karim("GET", f"/api/manual/{uid}/page?doc=TX900-manual-(EN).pdf&page=2&lang=en")[0] == 200)
    check("the start screen still has the others", len(equipment()) >= 1)

    print("Corrections")
    page = get(f"{HERE}/{uid}/code?code=E03")
    check("the code page has the page picture and the text", f"{HERE}/{uid}/page/2.jpg" in page and "Encoder wire loose" in page)
    check("the picture opens for the admin only", admin("GET", f"{HERE}/{uid}/page/2.jpg")[0] == 200 and karim("GET", f"{HERE}/{uid}/page/2.jpg")[0] in DENIED)
    fix = {"old": "E03", "code": "E03", "description": "Encoder fault", "level": "", "page": "2", "subcode": "", "cause": "Encoder wire loose", "solution": "Fasten the encoder wire"}
    check("a page that does not exist is refused", "between 1 and 3" in post(f"{HERE}/{uid}/code", **(fix | {"page": "9"}))[1].decode())
    check("a code that exists is refused", "already in the list" in post(f"{HERE}/{uid}/code", **(fix | {"code": "e-01"}))[1].decode())
    post(f"{HERE}/{uid}/code", **fix)
    rows = {r[0] for r in database("SELECT problem FROM knowledge WHERE equipment_id = ?", uid)}
    check("a corrected code is used at once", any("Encoder wire loose [E03: Encoder fault]" == r for r in rows), rows)
    post(f"{HERE}/{uid}/code/remove", code="E02")
    rows = {r[0] for r in database("SELECT problem FROM knowledge WHERE equipment_id = ?", uid)}
    check("a removed code is gone", not any("Door contact" in r for r in rows), rows)
    post(f"{HERE}/{uid}/code", old="", code="E55", description="Added <b>by hand</b>", page="2", subcode="", cause="Something", solution="Do it")
    check("an added code is there, as plain text", "Added &lt;b&gt;by hand" in get(f"{HERE}/{uid}"))
    check("wrong pages are explained", "between 1 and 3" in post(f"{HERE}/{uid}/pages", pages="7-9", named="0")[1].decode())
    post(f"{HERE}/{uid}/pages", pages="২", named="0")
    u = wait(uid, "check", "failed")
    check("read again: back to the check, not in use", u["state"] == "check" and "Test TX900" not in equipment() and "2 fault codes ready" in get(f"{HERE}/{uid}"), u)

    print("Extra and general documents")
    post(f"{HERE}/{uid}/use", name="Test TX900", brand="Testmaker", model="TX900", role="new")
    extra = send(admin, [("TX900 supplement.pdf", manual("TX900", ["E77 | Extra fault | Extra cause | Extra solution"]))])[2]
    wait(extra, "check", "failed")
    check("the same model is offered as an extra document", state(extra)["info"]["role"] == "with:" + uid, state(extra)["info"])
    check("a second name is refused", "Another manual has this name" in post(f"{HERE}/{extra}/use", name="test tx900", role="with:" + uid)[1].decode())
    post(f"{HERE}/{extra}/use", name="TX900 supplement", role="with:" + uid)
    general = send(admin, [("rules.pdf", pdf([["Company rules", "The word platypus is only in this document about lifts."]]))])[2]
    wait(general, "check", "failed")
    post(f"{HERE}/{general}/use", name="Company rules", role="general")
    check("neither is on the start screen", set(equipment()) & {"TX900 supplement", "Company rules"} == set(), equipment())
    look = f"""
import sys; sys.path.insert(0, {str(ROOT)!r})
from app import knowledge, manuals
ids = manuals.case_ids({{"equipment_id": {uid!r}}})
print(ids == [{uid!r}, {extra!r}], bool(knowledge.find_fault(ids, "E77")), len(manuals.search_pages(ids, "zebrafish")),
      len(manuals.search_pages(ids, "platypus")), len(manuals.search_pages(ids, "platypus", scope="other")),
      manuals.page_blocks(ids, "rules.pdf", [1])[0]["title"].startswith("GENERAL DOCUMENT Company rules (ideas only"))"""
    import os
    r = subprocess.run([sys.executable, "-c", look], capture_output=True, text=True, env={**os.environ, "DATA_DIR": str(tmp), "MOCK_AI": "1"})
    check("a case finds its extra document; a general one only as an idea", r.stdout.split() == ["True", "True", "2", "0", "1", "True"], r.stdout + r.stderr[-500:])

    print("Generator, Word, photos, scans")
    gen = send(admin, [("DSX.pdf", manual("DSX77", ["E09 | Low oil pressure | Oil level low | Add oil"]))], "generator")[2]
    wait(gen, "check", "failed")
    check("a part manual needs a model", "Enter the model" in post(f"{HERE}/{gen}/use", name="DSX77 controller", role="part", field="controller_model", text=" , ")[1].decode())
    post(f"{HERE}/{gen}/use", name="DSX77 controller", role="part", field="controller_model", text="DSX77, DSX78")
    admin("POST", "/api/cases", {"equipment_id": "generator-any", "site": "Test house", "unit_id": "G-1"})
    with sqlite3.connect(tmp / "mad_ai.sqlite3") as con:
        con.execute("UPDATE units SET record = ? WHERE unit_id = 'G-1'", (json.dumps({"controller_model": {"value": "dsx-78 MkII"}}),))
    check("it fits the generator with this controller", "Fits now: G-1" in get(f"{HERE}/{gen}"))
    word = io.BytesIO()
    with zipfile.ZipFile(word, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                   '<w:p><w:r><w:t>FAULT TABLE Model: WD5</w:t></w:r></w:p><w:tbl><w:tr>' + "".join(
                       f"<w:tc><w:p><w:r><w:t>{x}</w:t></w:r></w:p></w:tc>" for x in ("E31", "Word fault", "Word cause", "Word solution"))
                   + "</w:tr></w:tbl></w:body></w:document>")
    doc = send(admin, [("notes.docx", word.getvalue())])[2]
    check("a Word file is read", wait(doc, "check", "failed")["state"] == "check" and "1 fault codes ready" in get(f"{HERE}/{doc}"), state(doc))
    check("its code page shows the text", "Word solution" in get(f"{HERE}/{doc}/code?code=E31"))
    from PIL import Image
    photos = []
    for n in (10, 2):
        out = io.BytesIO()
        Image.new("RGB", (300, 400), (n * 20, 255, 255)).save(out, "JPEG")
        photos.append((f"page {n}.jpg", out.getvalue()))
    shots = send(admin, photos)[2]
    u = wait(shots, "check", "failed")
    check("photos become pages and are read", u["state"] == "check" and u["pages"] == 2 and u["file"] == "page-2.pdf", u)
    check("a broken photo is explained", "photos cannot be read" in send(admin, [("x.jpg", b"\xff\xd8 broken")])[1])
    scan = send(admin, [("scan.pdf", manual("SC1", ["E05 | A | B | C"], [[]] * 25))])[2]
    u = wait(scan, "scan", "check", "failed")
    page = get(f"{HERE}/{scan}")
    check("a long scan asks first, with the cost", u["state"] == "scan" and "25 of 28 pages" in page and "US cents" in page, u)
    post(f"{HERE}/{scan}/scan", read="read")
    u = wait(scan, "check", "failed")
    text = json.loads((tmp / "manuals" / scan / "scan.manual.json").read_text())["pages"][1]
    check("then it is read from the pictures", u["state"] == "check" and not u["scanned"] and text.startswith("[scanned page]"), u)

    print("Switch off and delete")
    post(f"{HERE}/{uid}/off")
    check("switched off: gone from the list and the knowledge", "Test TX900" not in equipment() and not database("SELECT 1 FROM knowledge WHERE equipment_id = ?", uid))
    status, _ = karim("GET", f"/api/cases/{case}")
    check("an old case still opens, with its page pictures", status == 200 and karim("GET", f"/api/manual/{uid}/page?doc=TX900-manual-(EN).pdf&page=2&lang=en")[0] == 200, status)
    post(f"{HERE}/{uid}/use", name="Test TX900", role="new")
    check("on again", "Test TX900" in equipment())
    post(f"{HERE}/{shots}/delete")
    check("deleted with its files", not (tmp / "manuals" / shots).exists() and admin("GET", f"{HERE}/{shots}")[0] == 404)
    check("strange addresses find nothing", admin("GET", f"{HERE}/..%2f..")[0] == 404 and karim("GET", "/api/manual/%2e%2e/page?doc=x.pdf&page=1")[0] == 404)
    pages = "".join(get(x) for x in (HERE, HERE + "/add", f"{HERE}/{uid}", f"{HERE}/{gen}", f"{HERE}/{uid}/code"))
    left = re.sub("অ্যাডমিন", "", pages)
    check("the pages are only in English", not re.search("[\u0980-\u09ff]", left), re.findall("[\u0980-\u09ff ]{4,}", left)[:5])

    print("Another folder's manuals")
    with tempfile.TemporaryDirectory() as other:
        shutil.copytree(tmp, Path(other) / "data")
        for p in (Path(other) / "data" / "manuals").glob("up-*"):
            if p.name not in (uid, gen):
                shutil.rmtree(p)
        with tempfile.TemporaryDirectory() as fresh:
            env = {**os.environ, "DATA_DIR": fresh, "MOCK_AI": "1"}
            bring = lambda: subprocess.run([sys.executable, str(ROOT / "scripts" / "import_data.py"), str(Path(other) / "data" / "mad_ai.sqlite3")], capture_output=True, text=True, env=env)
            r = bring()
            check("merging brings the uploaded manuals", "2 manuals" in r.stdout and (Path(fresh) / "manuals" / uid / "equipment.json").exists(), r.stdout + r.stderr[-400:])
            check("a second time changes nothing", "manuals" not in bring().stdout)

    print("Websites")
    page = get("/admin/sites")
    check("both lists are shown, for admins only", all(x in page for x in ("elevatorworld.com", "cummins.com")) and karim("GET", "/admin/sites")[0] in DENIED)
    add = lambda site, module="lift": post("/admin/sites", module=module, site=site)
    sites = lambda module="lift": subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r})\nfrom app import sites; print(*sites.allowed({module!r}))"],
                                                 capture_output=True, text=True, env={**os.environ, "DATA_DIR": str(tmp)}).stdout.split()
    before = sites()
    check("an address becomes a website", add("https://www.KONE.com/en/service?x=1")[0] == 303 and sites() == before + ["kone.com"], sites())
    check("only for its own type", "kone.com" not in sites("generator"))
    check("twice, nonsense and blocked ones are refused", "already in the list" in add("kone.com")[1].decode() and "Enter the address" in add("not a site")[1].decode()
          and "does not let the AI" in add("blocked.example.com")[1].decode() and sites() == before + ["kone.com"])
    post("/admin/sites/remove", module="lift", site="eng-tips.com")
    post("/admin/sites/remove", module="lift", site="kone.com")
    check("removed", sites() == [s for s in before if s != "eng-tips.com"], sites())
    add("eng-tips.com")
    check("and put back", sites() == before)
    for s in before:
        post("/admin/sites/remove", module="lift", site=s)
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r})\nfrom app import ai, config, engine; config.MOCK_AI = False\n"
                        "print(engine.internet_allowed({'id': 'x', 'module': 'lift'}, {}, 'search the internet'), ai.internet_research('x', 'y'))"],
                       capture_output=True, text=True, env={**os.environ, "DATA_DIR": str(tmp), "MOCK_AI": "1", "ANTHROPIC_API_KEY": "none"})
    check("an empty list means no search at all", "no approved websites" in r.stdout and "no internet search" in r.stdout and "does not search the internet" in get("/admin/sites"), r.stdout + r.stderr[-400:])
    log = get("/admin/log")
    check("everything is in the action log", all(x in log for x in ("manual uploaded", "manual in use", "manual switched off", "manual deleted", "website added")))


if __name__ == "__main__":
    with_server(run, 1)
    print(f"\n{len(failed)} FAILED: " + "; ".join(failed) if failed else "\nOK: all checks passed.")
    sys.exit(bool(failed))
