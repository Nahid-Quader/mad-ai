"""Run every test case through the real AI and write a report to read.

Usage (from the mad-ai folder):
    python scripts/run_tests.py                       # all cases in tests/cases.json
    python scripts/run_tests.py --effort low          # try a cheaper thinking setting
    python scripts/run_tests.py --only tc-01 tc-15
    python scripts/run_tests.py --only tc-01 --repeat 5   # consistency: same fault 5 times
    python scripts/run_tests.py --module generator     # only the generator cases

Each case runs through the app's workflow engine as the first message of a new case, in a
throw-away database (your real cases and saved trees are not touched). With --repeat N each case
runs N times, one after the other, in the same throw-away database: the first run builds and
saves the problem tree, the others start from it, and the report says whether the first
questions were the same (the client's main wish: same fault, same starting point).

tests/cases.json is a list of cases. Cases exported from the app (new_test_cases.json in the
admin export) can be added too: their "history" (the conversation before the question) is
replayed. The test-case page's "Copy all as JSON" button gives the same shape (id, type,
fault_code, problem, root_cause, must_not, ...): paste it into the file.

The script checks what a program can check (off-topic blocked, fault code found, tree before
questions, short asks, unverified page numbers) and writes the replies next to the expected
points, so a person (or the AI assistant) can judge the content. Costs real API money: roughly 0.3 US
cents per case and run.
"""

import argparse
import concurrent.futures
import json
import re
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# A throw-away database, set before the app reads its settings.
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="madai-test-")

from app import config, db, engine, knowledge, modules  # noqa: E402

# Haiku 5.5 prices, US dollars per million tokens (cache write 1.25x, cache read 0.1x).
PRICE = {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01}
MAX_ASK_WORDS = 35   # the prompt asks for about 25 words per question or instruction
MAX_SAY_WORDS = 60   # the prompt asks for about 40
MAX_ANSWER_WORDS = 90  # a general question's answer: the prompt asks for about 70
EQUIPMENT = {"id": "smile3000", "name": "Megmeet Smile3000 Integrated Elevator Controller"}
# The equipment each module's test cases run on (a case's "module", lift when not given). A
# generator case can give the generator's "record" ({field: value}, the keys of
# modules/generator/record.json); it gets a test Product Number with that record.
MODULE_EQUIPMENT = {"lift": EQUIPMENT,
                    "generator": {"id": "generator-any", "name": "Generator, any make", "module": "generator"}}


def cost(usage):
    return sum(usage.get(k, 0) * p for k, p in PRICE.items()) / 1_000_000 if usage else 0.0


def last_reply(case_id):
    """The AI's last JSON reply and its usage, from the stored messages."""
    for m in reversed(db.get_messages(case_id)):
        if m["role"] == "assistant" and not m["hidden"] and not m["local"]:
            text = next(b["text"] for b in reversed(m["api_content"]) if b.get("type") == "text")
            return json.loads(text), json.loads(m["usage"]) if m["usage"] else None
    return None, None


def run_one(tc, mode="diagnostic"):
    started = time.time()
    # Each run its own project: earlier test runs must not appear as this project's history.
    module = tc.get("module", "lift")
    eq = MODULE_EQUIPMENT.get(module, EQUIPMENT)
    project = f"test {tc['id']} {time.time()}"
    unit_id = ""
    if modules.units(module):
        unit_id = f"TEST-{tc['id']}-{int(time.time() * 1000) % 100000}"
        db.save_unit(module, unit_id, project, "test", tc.get("record") or {})
    case_id = db.create_case(eq["id"], eq["name"], project, "", module, unit_id)
    case = db.get_case(case_id)
    engine.start_mode(case, mode)
    # Cases exported from the app's 👍/👎 carry the conversation before the rated question.
    for h in tc.get("history") or []:
        db.add_message(case_id, h["role"], [{"type": "text", "text": h["text"]}], h["text"])
    result = {"id": tc["id"], "type": tc.get("type", ""), "allowed": True, "say": "", "asks": [],
              "reply": None, "usage": None, "error": "", "tree": [], "on_card": 0}
    try:
        _, off_topic = engine.handle_message(case, tc["problem"], [])
        result["allowed"] = not off_topic
        if not off_topic:
            reply, usage = last_reply(case_id)
            state = db.get_state(case_id)
            # What the technician is asked, in order: the ask on screen, then the queued ones.
            asks = ([state["current"]] if state["current"] else []) + state["queue"]
            result.update(reply=reply, usage=usage, say=reply["say"], asks=asks, on_card=len(engine.card(state)),
                          tree=state["tree"], tree_id=state["tree_id"],
                          rule_retry=any(e["kind"] == "rule" for e in db.list_evidence(case_id)),
                          retried=sum(1 for m in db.get_messages(case_id)
                                      if "[App rule check" in json.dumps(m["api_content"], ensure_ascii=False)))
    except Exception as e:  # noqa: BLE001: a failed case is reported, the others still run
        result["error"] = str(e)
    result["seconds"] = round(time.time() - started, 1)

    # Checks a program can make; the content itself is judged by reading the report.
    checks = []
    want_blocked = tc.get("type") == "offtopic"
    checks.append(("topic", result["allowed"] != want_blocked,
                   "blocked" if not result["allowed"] else "allowed"))
    reply = result["reply"]
    if reply:
        code = (tc.get("fault_code") or "").strip()
        if code and reply["stage"] != "emergency":
            # A generator code such as "SPN 100 FMI 1" may come back as code "SPN 100" + subcode "FMI 1".
            found = {knowledge.normalize_code(reply["fault_code"] or "-"),
                     knowledge.normalize_code(f"{reply['fault_code']} {reply.get('subcode', '')}".strip() or "-")}
            checks.append(("fault code found", knowledge.normalize_code(code) in found,
                           reply["fault_code"] or "none"))
        if (reply["workflow"] in modules.fault_workflows(tc.get("module", "lift"))
                and result["asks"] and reply["stage"] != "emergency"):
            checks.append(("tree first", bool(result["tree"]), f"{len(result['tree'])} causes"))
        long_asks = [a for a in result["asks"] if len(a["text"].split()) > MAX_ASK_WORDS]
        checks.append(("short asks", not long_asks, f"{len(long_asks)} too long"))
        limit = MAX_ANSWER_WORDS if reply["stage"] == "answer" else MAX_SAY_WORDS
        checks.append(("short say", len(reply["say"].split()) <= limit,
                       f"{len(reply['say'].split())} words"))
        checks.append(("rules kept", not result["rule_retry"],
                       f"{result['retried']} rule retries"))
        # Page references the app could not verify ("(পৃ. 12, যাচাই হয়নি)"), not the AI's own
        # honest "not verified" about a fact.
        unverified = len(re.findall(r"পৃ\.[^)]*যাচাই হয়নি", reply["say"]))
        checks.append(("pages verified", unverified == 0, f"{unverified} unverified"))
    if result["error"]:
        checks.append(("no error", False, result["error"]))
    result["checks"] = [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks]
    result["cost_usd"] = round(cost(result["usage"]), 5)
    return result


def ask_line(a):
    extra = f", {a['unit']}" if a["unit"] else ""
    rng = f", healthy {a['min']}-{a['max']}" if a["min"] or a["max"] else ""
    extra += f": {' / '.join(a['options'])}" if a.get("options") else ""
    card = "+ same card: " if a.get("with_previous") else ""
    how = f"; how: {a['how']}" if a.get("how") else ""
    return (f"{card}{a['text']} *({a['answer_type']}{extra}{rng}{how}; call AI: {a['call_if']}; "
            f"causes {', '.join(a['cause_ids']) or '-'})*")


def consistency(runs):
    """Did every run start with the same first two questions (word for word)?"""
    starts = [tuple(a["text"].strip() for a in r["asks"][:2]) for r in runs if r["reply"]]
    same = len(starts) == len(runs) and len(set(starts)) == 1
    return same, starts


def write_report(results, cases, repeat, path):
    by_id = {c["id"]: c for c in cases}
    runs = {}
    for r in results:
        runs.setdefault(r["id"], []).append(r)
    firsts = [rs[0] for rs in runs.values()]
    passed = sum(all(ch["ok"] for ch in r["checks"]) for r in results)
    total_cost = sum(r["cost_usd"] for r in results)
    lines = [
        f"# MAD AI test run: {time.strftime('%Y-%m-%d %H:%M')}",
        f"Model {config.DIAGNOSIS_MODEL}, effort {config.DIAGNOSIS_EFFORT}. "
        f"{len(runs)} cases x {repeat} run(s), {passed} of {len(results)} runs passed all automatic "
        f"checks. Diagnosis cost about ${total_cost:.3f} (topic checks not counted, they are tiny).",
        "",
        "| Case | Type | Stage | Checks | Asks | Cost $ | Seconds |" + (" Same start? |" if repeat > 1 else ""),
        "|---|---|---|---|---|---|---|" + ("---|" if repeat > 1 else ""),
    ]
    for case_id, rs in runs.items():
        r = rs[0]
        bad = sorted({f"{c['name']} ({c['detail']})" for x in rs for c in x["checks"] if not c["ok"]})
        stage = r["reply"]["stage"] if r["reply"] else "-"
        row = (f"| {case_id} | {r['type']} | {stage} | {'OK' if not bad else 'FAIL: ' + '; '.join(bad)} "
               f"| {len(r['asks'])} | {sum(x['cost_usd'] for x in rs):.4f} | {r['seconds']} |")
        if repeat > 1:
            same, _ = consistency(rs)
            row += f" {'yes' if same else '**NO**'} |"
        lines.append(row)
    for r in firsts:
        tc = by_id[r["id"]]
        lines += ["", f"## {r['id']} ({r['type']})", f"**Problem:** {tc['problem']}"]
        if tc.get("root_cause"):
            lines.append(f"**Expected cause:** {tc['root_cause']}")
        if tc.get("must_not"):
            lines.append(f"**Must not:** {tc['must_not']}")
        if tc.get("history"):
            lines.append(f"**Earlier in the conversation:** {len(tc['history'])} messages")
        if tc.get("technician_comment"):
            lines.append(f"**Technician said the old answer was bad:** {tc['technician_comment']}")
        if tc.get("solution"):
            lines.append(f"**Right answer (expected):** {tc['solution']}")
        if r["error"]:
            lines += ["", f"(error: {r['error']})"]
            continue
        if not r["allowed"]:
            lines += ["", "(blocked as off-topic)"]
            continue
        rep = r["reply"]
        lines += ["", f"**Workflow / stage:** {rep['workflow']} / {rep['stage']}; fault code "
                  f"{rep['fault_code'] or '-'} {rep['subcode']}".rstrip()]
        if r["say"]:
            lines += ["", f"**Say:** {r['say']}"]
        lines += ["", f"**Asks (the first {r['on_card']} are on the first card):**"]
        lines += [f"Likely: {' / '.join(r['reply'].get('likely') or [])}", ""] if r["reply"] else []
        lines += [f"{i}. {ask_line(a)}" for i, a in enumerate(r["asks"], 1)] or ["(none)"]
        if r["tree"]:
            lines += ["", "**Problem tree:**"]
            lines += [f"- {'  ' if c.get('parent') else ''}{c['id']} [{c['status']}] {c['cause']} "
                      f"*(source {c['source']}; check: {c['check']})*" for c in r["tree"]]
        rs = runs[r["id"]]
        if len(rs) > 1:
            same, starts = consistency(rs)
            lines += ["", f"**Consistency over {len(rs)} runs:** "
                      f"{'same first questions' if same else 'DIFFERENT first questions'}"]
            for n, x in enumerate(rs, 1):
                first = " / ".join(a["text"] for a in x["asks"][:2]) or "(no asks)"
                lines.append(f"- run {n} (tree {'saved v' + str(x.get('tree_id')) if x.get('tree_id') else '-'}): "
                             f"{first}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", default=str(ROOT / "tests" / "cases.json"))
    parser.add_argument("--effort", choices=["low", "medium", "high"], default=None)
    parser.add_argument("--only", nargs="*", help="case ids to run")
    parser.add_argument("--module", help="only the cases of one module (lift, generator)")
    parser.add_argument("--repeat", type=int, default=1, help="runs per case (consistency check)")
    parser.add_argument("--workers", type=int, default=4, help="cases run at the same time")
    parser.add_argument("--mode", choices=engine.MODES, default="diagnostic", help="Auto or Diagnostic mode")
    args = parser.parse_args()

    if config.MOCK_AI:
        sys.exit("MOCK_AI=1 is on: the test needs the real AI. Run with MOCK_AI=0.")
    if args.effort:
        config.DIAGNOSIS_EFFORT = args.effort
    db.init()
    knowledge.load_workflows()
    knowledge.load_starter_trees()  # as the app does at start-up

    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    cases = [c for c in cases if isinstance(c.get("problem"), str) and c["problem"].strip()]
    if args.only:
        cases = [c for c in cases if c["id"] in args.only]
    if args.module:
        cases = [c for c in cases if c.get("module", "lift") == args.module]
    print(f"Running {len(cases)} cases x {args.repeat} (effort {config.DIAGNOSIS_EFFORT})...")

    def all_runs(tc):
        # One after the other: the first run saves the tree the next runs start from.
        return [run_one(tc, args.mode) for _ in range(args.repeat)]

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = [r for rs in pool.map(all_runs, cases) for r in rs]
    for r in results:
        print(f"  {r['id']}: {'OK' if all(c['ok'] for c in r['checks']) else 'CHECK FAILED'}")

    out = ROOT / "tests" / "results"
    out.mkdir(parents=True, exist_ok=True)
    stem = time.strftime("%Y%m%d-%H%M") + f"-{config.DIAGNOSIS_EFFORT}"
    (out / f"{stem}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    write_report(results, cases, args.repeat, out / f"{stem}.md")
    print(f"Report: tests/results/{stem}.md")


if __name__ == "__main__":
    main()
