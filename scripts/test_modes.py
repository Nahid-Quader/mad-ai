"""Check the Auto and Diagnostic modes: free (fake AI answers), throw-away data folder.

Usage: .venv/bin/python scripts/test_modes.py      (a few seconds; prints OK or what failed)
"""

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
tmp = tempfile.TemporaryDirectory()
# Before the app is loaded: never the real data, never the real AI.
os.environ.update(DATA_DIR=tmp.name, MOCK_AI="1", ANTHROPIC_API_KEY="none", PRACTICE="0")

from app import ai, config, db, engine, knowledge, manuals  # noqa: E402

failed = []


def check(what, ok, got=""):
    print(("  ok    " if ok else "  FAILED  ") + what + ("" if ok else f"   got: {str(got)[:400]}"))
    if not ok:
        failed.append(what)


def new(module, mode, language="en"):
    eq = next(e for e in manuals.list_equipment() if (e.get("module") or "lift") == module)
    case = db.get_case(db.create_case(eq["id"], eq["name"], f"Tower {module}", "", module, "", language))
    engine.start_mode(case, mode)
    return case


state = lambda case: db.get_state(case["id"])
write = lambda case, text="It stops sometimes": engine.handle_message(case, text, [])[0]
press = lambda case, result, values=(): engine.handle_result(case, result, values)
status = lambda case: {c["id"]: c["status"] for c in state(case)["tree"]}
note = lambda case: next(m["api_content"][0]["text"] for m in reversed(db.get_messages(case["id"])) if m["role"] == "system")


def run(module):
    print(f"Auto mode: {module}")
    case = new(module, "auto")
    last = write(case)[-1]
    check("the first answer is a solution, not the opening questions", last["solution"] and last["guess"] == 1, last)
    check("with the test and the likely causes", last["asks"][-1]["answer_type"] == "verify" and last["likely"], last)
    check("the lockout step is still added", [a.get("lock", False) for a in last["asks"]].count(True) == 1, last["asks"])
    check("the AI is told the mode", "Mode: Auto. Solution 1 of 3 is next." in note(case), note(case))
    saved = db.active_tree(state(case)["concept_id"]) if state(case)["concept_id"] else None
    check("a saved tree starts with questions, never with the solution's steps",
          not saved or (saved["opening"] and "সমাধান" not in saved["opening"][0]["text"]), saved)
    out, solved = press(case, "not_solved", ["done"])
    check("Not Solved: the next solution at once", out[-1]["solution"] and out[-1]["guess"] == 2 and not solved, out[-1])
    check("the first cause is now less likely, the second suspected", (status(case)["c1"], status(case)["c2"]) == ("less_likely", "suspected"), status(case))
    out, _ = press(case, "not_solved", ["problem"])
    check("a step that could not be done proves nothing about the cause", status(case)["c2"] == "suspected", status(case))
    check("and the next reply asks about it first, without using a try", out[-1]["ask"] and not out[-1]["solution"]
          and engine.attempts(case["id"]) == 2 and "best clue" in note(case), out[-1])
    out = engine.handle_answer(case, ["The screw is stuck"])
    check("third solution", out[-1]["guess"] == 3 and "best clue" not in note(case), out[-1])
    out, _ = press(case, "not_solved")
    check("after three: Diagnostic by itself, said in the chat", state(case)["mode"] == "diagnostic" and [m["mode"] for m in out if m.get("mode")] == ["diagnostic"], out)
    check("it goes on with questions, not with the report", out[-1]["ask"] and not out[-1]["solution"] and state(case)["stage"] != "escalate", out[-1])
    check("the AI knows what did not work", "Mode: Diagnostic." in note(case) and "3 solution(s) did not work" in note(case), note(case))
    check("and that Diagnostic has its own tries", "3 solutions of its own, 0 used (those of Auto mode do not count)" in note(case), note(case))
    check("Diagnostic has its own three tries", engine.attempts(case["id"]) == 0 and engine.attempts(case["id"], all_modes=True) == 3)

    case = new(module, "auto")
    last = write(case, "It stops sometimes?")[-1]
    check("a question that is really needed can be asked", last["ask"] and not last["solution"] and len(last["asks"]) == 2, last)
    out = engine.handle_answer(case, ["yes", "last week"])
    check("then the solution", out[-1]["solution"] and out[-1]["guess"] == 1, out[-1])
    out, _ = press(case, "new_error")
    check("a new error stays in Auto and starts at the first solution", state(case)["mode"] == "auto" and engine.attempts(case["id"]) == 0)
    check("changing the mode there needs no AI answer and keeps the question", engine.set_mode(case, "diagnostic") == []
          and state(case)["mode"] == "diagnostic" and state(case)["current"]["error"])

    print(f"Changing the mode by hand: {module}")
    case = new(module, "diagnostic")
    check("before the first message", engine.set_mode(case, "auto") == [] and state(case)["mode"] == "auto" and engine.set_mode(case, "diagnostic") == [])
    last = write(case)[-1]
    check("Diagnostic still starts with the questions", last["ask"] and not last["solution"] and state(case)["opening_used"] == 1, last)
    check("the same mode again does nothing", engine.set_mode(case, "diagnostic") == [])
    count = len(db.get_messages(case["id"]))
    real, ai.diagnose = ai.diagnose, lambda *a, **k: (_ for _ in ()).throw(ai.AIError("no connection"))
    try:
        engine.set_mode(case, "auto")
        check("an AI error is reported", False)
    except ai.AIError:
        check("after an AI error the case is as it was", state(case)["mode"] == "diagnostic" and state(case)["current"]
              and len(db.get_messages(case["id"])) == count)
    ai.diagnose = real
    value = {"yes_no": "yes", "choice": "0", "number": "5"}[engine.card(state(case))[0]["answer_type"]]
    out = engine.set_mode(case, "auto", [value])
    check("in the middle: a solution at once", out[-1]["solution"] and out[-1]["guess"] == 1 and state(case)["mode"] == "auto", out)
    check("the answers given so far go along", out[0]["answers"] and out[1]["mode"] == "auto"
          and any("Answers to your questions" in str(m["api_content"]) and "Auto mode" in str(m["api_content"]) for m in db.get_messages(case["id"])), out)
    out = engine.set_mode(case, "diagnostic")
    check("and back", out[-1]["ask"] and state(case)["mode"] == "diagnostic", out)
    try:
        engine.set_mode(case, "fast")
        check("an unknown mode is refused", False)
    except engine.AnswerError:
        check("an unknown mode is refused", True)


def limits():
    print("Limits")
    case = new("lift", "auto")
    write(case, "Why does it stop?")
    calls = []
    def asks_again(case, history, system, handlers=None):
        """An AI that asks three times and then gives a solution. calls: was it reminded of the solution?"""
        calls.append("times without a solution" in str(history[-1]["api_content"]))
        told = len(calls) > 3
        reply = {"workflow": "error_code", "stage": "repair" if told else "investigate", "fault_code": "", "subcode": "", "recorded": [], "tree_new": [],
                 "tree_status": [{"id": "c1", "status": "suspected", "reason": ""}], "say": "", "likely": [], "problem_name": "", "opening": [], "opening_answered": [],
                 "asks": [dict(ai._MOCK_ASK, text="Look again?", answer_type="done" if told else "yes_no", call_if="always")]}
        return [{"role": "assistant", "content": [{"type": "text", "text": "{}"}]}], reply, "mock", None
    real, ai.diagnose = ai.diagnose, asks_again
    out = engine.handle_answer(case, ["yes", "x"])
    check("a second question card is allowed", not out[-1]["solution"] and calls == [False], calls)
    out = engine.handle_answer(case, ["yes"])
    check("then the AI is reminded of the solution, but its question is shown and not sent back",
          out[-1]["ask"] and not out[-1]["solution"] and calls == [False, True], calls)
    engine.handle_answer(case, ["yes"])
    out = engine.handle_answer(case, ["yes"])
    check("the reminder stays until the solution comes", out[-1]["solution"] and calls == [False, True, True, True], calls)
    engine.handle_result(case, "not_solved", ["done"] * (len(out[-1]["asks"]) - 1))
    check("after a solution the questions are counted from the start", calls[4:] == [False], calls)
    ai.diagnose = real

    def reply_with(first, then):
        """An AI that gives stage "first", and "then" after the app's rule check."""
        def answer(case, history, system, handlers=None):
            told = "[App rule check" in str(history[-1]["api_content"]) + str(history[-2]["api_content"])
            calls.append(told)
            stage = then if told else first
            reply = {"workflow": "error_code", "stage": stage, "fault_code": "", "subcode": "", "recorded": [], "tree_new": [],
                     "tree_status": [{"id": "c1", "status": "suspected", "reason": ""}], "say": "x", "likely": [], "problem_name": "", "opening": [],
                     "opening_answered": [], "asks": [dict(ai._MOCK_ASK, text="Look?", answer_type="done" if stage == "repair" else "yes_no", call_if="always")]}
            return [{"role": "assistant", "content": [{"type": "text", "text": "{}"}]}], reply, "mock", None
        return answer
    def in_diagnostic(first, then):
        c = new("lift", "auto")
        write(c)
        for _ in range(3):
            press(c, "not_solved")
        calls.clear()
        ai.diagnose = reply_with(first, then)
        while not calls:
            a = engine.card(state(c))
            engine.handle_answer(c, ["unknown"] * len(a))
        ai.diagnose = real
        return state(c)["stage"]
    check("Diagnostic gives up too early: sent back once", in_diagnostic("escalate", "investigate") == "investigate" and calls == [False, True], calls)
    check("it may still end there (the technician asked, or it is not safe)", in_diagnostic("escalate", "escalate") == "escalate" and calls == [False, True], calls)
    case = new("lift", "auto")
    write(case)
    calls.clear()
    ai.diagnose = reply_with("repair", "recovery")
    out, _ = press(case, "not_solved", ["done", "problem"])
    ai.diagnose = real
    check("a step went wrong and the AI does not ask: sent back once", calls == [False, True] and not out[-1]["solution"], calls)
    case = new("lift", "auto")
    write(case)
    calls.clear()
    ai.diagnose = reply_with("repair", "recovery")
    press(case, "not_solved", ["done", "done"])
    ai.diagnose = real
    check("nothing went wrong: the next solution at once", calls == [False], calls)

    case = new("lift", "auto")
    write(case)
    press(case, "not_solved", ["done", "done"])
    press(case, "solved", ["done", None])
    engine.on_close(case)
    fix = db.get_experience(case["id"])["fix"]
    check("only the steps of the solution that worked are learned", len(fix.splitlines()) == 1, fix)

    print("Found with the real AI (26 Dec)")
    lift = {"module": "lift", "language": "bn"}
    step = lambda text, kind="done": dict(ai._MOCK_ASK, text=text, answer_type=kind, call_if="if_no")
    locks = lambda module, *texts: [bool(a.get("lock")) for a in engine._as_solution(dict(lift, module=module), [step(x) for x in texts])]
    check("no lockout before the car is moved, but before the work",
          locks("lift", "Inspection mode-এ car-কে ৭ তলায় আনুন এবং hall door খুলুন।", "Main power বন্ধ করে lockout করুন।", "Contact পরিষ্কার করুন।") == [False, True, False, False])
    check("moving and working without the AI's own lockout: still locked out first",
          locks("lift", "Inspection mode-এ car-কে ৭ তলায় আনুন এবং contact পরিষ্কার করুন।", "Screw শক্ত করুন।")[0] is True)
    check("'it changes' is not 'replace', 'replace' still is", not any(locks("generator", "Controller-এর reading বদলায় কিনা দেখুন।"))
          and locks("generator", "Sensor বদলান।")[0] is True)
    check("'lock and tag' is a lockout step: no second one", locks("lift", "Inspection mode-এ car-কে ৭ তলার leveling-এ আনুন।",
          "Main MCB বন্ধ (OFF) করে lock ও tag লাগান, meter দিয়ে zero voltage দেখুন।", "Terminal screw শক্ত করুন।") == [False, True, False, False])
    def card_of(*kinds):
        c = db.get_case(db.create_case("smile3000", "x", "s", "", "lift", "", "bn"))
        engine.start_mode(c, "auto")
        s = engine.get_state(c)
        engine._apply(c, s, {"workflow": "physical", "stage": "root_cause", "fault_code": "", "problem_name": "", "say": "x", "recorded": [],
                             "opening": [], "opening_answered": [], "tree_status": [], "asks": [step(f"Step {i}", k) for i, k in enumerate(kinds)],
                             "tree_new": [{"id": "c1", "parent": "", "cause": "x", "source": "", "check": ""}]})
        return engine.is_solution(s)
    check("disconnect and measure is a check, not a solution", not card_of("done", "done", "number"))
    check("repair steps still are a solution", card_of("done", "done") and card_of("done", "number", "verify"))
    planned = {"mode": "diagnostic", "tree": [{"id": "c1", "cause": "x", "status": "open"}], "concept_id": "x", "tree_id": 1, "fault_code": "",
               "opening_used": 1, "current": None, "queue": [step("Planned question?", "yes_no")]}
    none = {"workflow": "physical", "stage": "investigate", "fault_code": "", "tree_new": [], "tree_status": [], "say": "", "problem_name": "",
            "opening": [], "opening_answered": [], "asks": []}
    texts = lambda st, rep: [a["text"] for a in engine.final_asks(st, rep)]
    check("the AI gives no new question: the one it planned comes", texts(planned, none) == ["Planned question?"]
          and engine.rule_problems(planned, none, "", "lift") == [])
    check("its new question replaces the planned one", texts(planned, dict(none, asks=[step("New?", "yes_no")])) == ["New?"])
    check("no old steps after a solution, a finished search or an emergency", not texts(dict(planned, queue=[dict(step("Old"), solution=True)]), none)
          and not texts(planned, dict(none, stage="answer")) and not texts(planned, dict(none, stage="emergency")))
    reply = {"workflow": "physical", "stage": "emergency", "fault_code": "", "tree_new": [{"id": "c1", "cause": "x"}], "tree_status": [], "say": "Stop!",
             "problem_name": "", "opening": [], "opening_answered": [], "asks": []}
    empty = {"mode": "auto", "current": None, "queue": [], "tree": [], "concept_id": "", "tree_id": None, "fault_code": "", "opening_used": 0}
    check("an emergency answer is never sent back", engine.rule_problems(empty, reply, "", "lift") == [] and
          engine.rule_problems(empty, dict(reply, stage="confirm"), "", "lift"))
    from types import SimpleNamespace as N
    efforts = []
    def cut_off(system, messages, last_round, module_id="lift", effort=""):
        efforts.append(effort)
        text = N(type="text", text="{}" if effort else "{", model_dump=lambda **k: {"type": "text", "text": "{}"})
        return N(stop_reason="end_turn" if effort else "max_tokens", content=[text], model="x",
                 usage=N(input_tokens=1, output_tokens=1, cache_read_input_tokens=0, cache_creation_input_tokens=0))
    real, ai._create, config.MOCK_AI = ai._create, cut_off, False
    try:
        turn, *_ = ai.diagnose(db.get_case(case["id"]), [{"role": "user", "api_content": [{"type": "text", "text": "x"}]}], "")
    finally:
        ai._create, config.MOCK_AI = real, True
    check("a cut-off answer is made once more, with less thinking", efforts == ["", "low"] and len(turn) == 1, efforts)

    print("Older databases")
    with sqlite3.connect(config.DB_PATH) as con:
        con.execute("ALTER TABLE case_state DROP COLUMN mode")
    db.init()
    check("a case from before stays Diagnostic", state(case)["mode"] == "diagnostic")


if __name__ == "__main__":
    db.init()
    knowledge.load_workflows()
    for m in ("lift", "generator"):
        run(m)
    limits()
    print(f"\n{len(failed)} FAILED: " + "; ".join(failed) if failed else "\nOK: all checks passed.")
    sys.exit(bool(failed))
