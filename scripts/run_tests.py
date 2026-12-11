"""Run every test case through the real AI and write a report to read.

Usage (from the mad-ai folder):
    python scripts/run_tests.py                 # all cases in tests/cases.json
    python scripts/run_tests.py --effort low    # try a cheaper thinking setting
    python scripts/run_tests.py --only claude-01 claude-15

tests/cases.json is a list of cases. Cases exported from the app (new_test_cases.json in the
admin export) can be added too: their "history" (the conversation before the question) is replayed. The test-case page's "Copy all as JSON" button gives the
same shape (id, type, fault_code, problem, root_cause, must_not, ...): paste it into the file.

Each case is one first message in a new case (nothing is saved in the app's database).
The script checks what a program can check (off-topic blocked, fault code named, length,
unverified page numbers) and writes the replies next to the expected points, so a person
(or Claude) can judge the content. Costs real API money: roughly 0.3 US cents per case.
"""

import argparse
import concurrent.futures
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import ai, config  # noqa: E402

# Claude Haiku 5.5 prices, US dollars per million tokens (cache write 1.25x, cache read 0.1x).
PRICE = {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01}
MAX_WORDS = 200  # the prompt asks for about 150 (investigating answers); above this counts as too long
CASE = {"equipment_id": "smile3000",
        "equipment_name": "Megmeet Smile3000 Integrated Elevator Controller", "site": "test"}


def cost(usage):
    return sum(usage.get(k, 0) * p for k, p in PRICE.items()) / 1_000_000 if usage else 0.0


def run_one(tc):
    text = tc["problem"]
    started = time.time()
    # Cases exported from the app's 👍/👎 carry the conversation before the rated question.
    earlier = [{"role": h["role"], "api_content": [{"type": "text", "text": h["text"]}],
                "display_text": h["text"]} for h in tc.get("history") or []]
    last_reply = next((h["display_text"] for h in reversed(earlier) if h["role"] == "assistant"), "")
    allowed = ai.check_topic(last_reply, text)
    result = {"id": tc["id"], "type": tc.get("type", ""), "allowed": allowed, "reply": "",
              "usage": None, "error": ""}
    if allowed:
        history = earlier + [{"role": "user", "api_content": [{"type": "text", "text": text}],
                              "display_text": text}]
        try:
            _, reply, _, _, usage = ai.diagnose(CASE, history)
            result.update(reply=reply, usage=usage)
        except ai.AIError as e:
            result["error"] = str(e)
    else:
        result["reply"] = ai.OFF_TOPIC_REPLY
    result["seconds"] = round(time.time() - started, 1)

    # Checks a program can make; the content itself is judged by reading the report.
    checks = []
    want_blocked = tc.get("type") == "offtopic"
    checks.append(("topic", allowed != want_blocked,
                   "blocked" if not allowed else "allowed"))
    if allowed and not result["error"]:
        words = len(result["reply"].split())
        checks.append(("length", words <= MAX_WORDS, f"{words} words"))
        code = (tc.get("fault_code") or "").strip()
        emergency = result["reply"].lstrip("* ").startswith("জরুরি")
        if code and not emergency:  # an emergency reply rightly skips the fault code
            checks.append(("fault code named", code in result["reply"], code))
        unverified = result["reply"].count("যাচাই হয়নি")
        checks.append(("pages verified", unverified == 0, f"{unverified} unverified"))
    if result["error"]:
        checks.append(("no error", False, result["error"]))
    result["checks"] = [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks]
    result["cost_usd"] = round(cost(result["usage"]), 5)
    return result


def write_report(results, cases, args, path):
    by_id = {c["id"]: c for c in cases}
    passed = sum(all(ch["ok"] for ch in r["checks"]) for r in results)
    total_cost = sum(r["cost_usd"] for r in results)
    lines = [
        f"# MAD AI test run: {time.strftime('%Y-%m-%d %H:%M')}",
        f"Model {config.DIAGNOSIS_MODEL}, effort {config.DIAGNOSIS_EFFORT}. "
        f"{len(results)} cases, {passed} passed all automatic checks. "
        f"Diagnosis cost about ${total_cost:.3f} (topic checks not counted, they are tiny).",
        "",
        "| Case | Type | Checks | Words | Cost $ | Seconds |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        bad = [f"{c['name']} ({c['detail']})" for c in r["checks"] if not c["ok"]]
        words = len(r["reply"].split()) if r["allowed"] else "-"
        lines.append(f"| {r['id']} | {r['type']} | {'OK' if not bad else 'FAIL: ' + '; '.join(bad)} "
                     f"| {words} | {r['cost_usd']:.4f} | {r['seconds']} |")
    for r in results:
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
        lines += ["", "**Reply:**", "", r["reply"] or f"(error: {r['error']})"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", default=str(ROOT / "tests" / "cases.json"))
    parser.add_argument("--effort", choices=["low", "medium", "high"], default=None)
    parser.add_argument("--only", nargs="*", help="case ids to run")
    parser.add_argument("--workers", type=int, default=4, help="cases run at the same time")
    args = parser.parse_args()

    if config.MOCK_AI:
        sys.exit("MOCK_AI=1 is on: the test needs the real AI. Run with MOCK_AI=0.")
    if args.effort:
        config.DIAGNOSIS_EFFORT = args.effort

    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    cases = [c for c in cases if isinstance(c.get("problem"), str) and c["problem"].strip()]
    if args.only:
        cases = [c for c in cases if c["id"] in args.only]
    print(f"Running {len(cases)} cases (effort {config.DIAGNOSIS_EFFORT})...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(run_one, cases))
    for r in results:
        print(f"  {r['id']}: {'OK' if all(c['ok'] for c in r['checks']) else 'CHECK FAILED'}")

    out = ROOT / "tests" / "results"
    out.mkdir(parents=True, exist_ok=True)
    stem = time.strftime("%Y%m%d-%H%M") + f"-{config.DIAGNOSIS_EFFORT}"
    (out / f"{stem}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    write_report(results, cases, args, out / f"{stem}.md")
    print(f"Report: tests/results/{stem}.md")


if __name__ == "__main__":
    main()
