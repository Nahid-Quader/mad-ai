"""Runs a case through the owner's workflow (version 2 plan, Module 1, Step 2).

The app is the conductor, the AI is the engineer:
- Before each AI reply the app adds a state note (a "system" message): workflow and stage, this
  controller's manual entry for the fault code, the saved tree for that fault, and the status of
  every cause. Same fault -> same saved tree and opening questions -> same starting point.
- The AI replies with fixed JSON (ai.TURN_SCHEMA): stage, recorded facts, tree changes, a short
  statement and an ordered list of asks.
- The app checks the owner's rules (tree first, cause before repair) and asks once more if they
  are broken; keeps every answer and result (evidence, only ever added); saves a new tree for a
  fault the first time; and shows the asks: facts needed together on one card (at most
  CARD_MAX), anything else alone. Answers that do not meet an ask's "call me back if" condition
  go straight to the next asks without an AI call.
- When the cause is found, the asks are the whole solution on one card: the steps, the test after the
  repair and the buttons Problem Solved / Not Solved / New Error (handle_result).
- Two modes (state["mode"]): "diagnostic" is all of the above; "auto" gives the most probable
  solution first, then the next (prompts.MODES), and goes on as diagnostic after AUTO_MAX of them.
"""

import re

from . import ai, config, db, i18n, knowledge, maintenance, manuals, modules, prompts, sites, situation
from .i18n import t

# Which workflows diagnose a fault comes from the case's module (modules.fault_workflows):
# lift: error_code, physical, electrical.
CAUSE_FOUND = ("suspected", "confirmed")
CARD_MAX = 5  # questions on one card (Nahid, 25 Dec)
CARD_TYPES = ("yes_no", "number", "choice", "text", "test")  # never a photo or an instruction
# Checks with the power off and checks with power on or the machine moving never share a card.
_POWER_OFF = re.compile(r"lock(ed)?[ -]?out|power (off|বন্ধ)|পাওয়ার বন্ধ|disconnect|isolat|megger", re.I)
_POWER_ON = re.compile(r"insulated|power (on|চালু)|inspection mode|(run|command|start) দিলে|crank", re.I)
_STOPPED = re.compile(r"(বন্ধ|bondho|stopped|off) (করে|রেখে|kore|অবস্থায়|obosthay)|(stop|switch off) the ", re.I)
# The solution card (Nahid, 25 Dec). After ATTEMPTS_MAX times "Not Solved": the report for the manufacturer.
ATTEMPTS_MAX = 3
# Auto mode (Nahid, 26 Dec): so many likely solutions, then step by step. After so many question cards
# without a solution the AI is reminded that the solution comes first; it may still ask.
MODES = ("auto", "diagnostic")
AUTO_MAX = 3
AUTO_CARDS = 2
STEP_TYPES = ("done", "yes_no", "number", "choice", "test", "text")
_RESTART = re.compile(r"restart|চালু(?! (হবে|করা যাবে|করবেন|করা) ?(না|নিষেধ))|(turn|switch|power)\b.{0,30}\bon\b", re.I)
# Work on a part: never without a lockout before it, also when the AI's step does not say so.
_HANDS_ON = re.compile(r"বদল(?!া[\u09df\u09af])|পরিষ্কার|পরিস্কার|শক্ত করু|টাইট|খুলে|খুলুন|লাগান|\b(replace|clean|tighten|remove|drain|bleed|refit|reconnect)\b", re.I)
# Moving the car needs the power on: with the AI's own lockout step after it, no lockout before it.
_MOVE_CAR = re.compile(r"(\bcar\b|\blift\b|লিফট).{0,60}(আনুন|নিয়ে যান|নিন)|\b(bring|move|run|drive)\b.{0,20}\b(car|lift)\b", re.I)
_UNLOCK = re.compile(r"lock\S* ?(খুল|সরা|তুল)|(remove|release|take off)\b.{0,20}lock", re.I)
_LOCK_WORDS = re.compile(r"battery.{0,25}(খুলে|খুলুন)|(lock|tag)\S* (লাগান|লাগিয়ে)", re.I)  # not work on a part
_LOCKOUT = re.compile(r"lock(ed)?[ -]?out|power (off|বন্ধ)|পাওয়ার বন্ধ|isolat|battery (disconnect|খুলে)", re.I)
_DONE_ASKED = re.compile(r"\s*(হ(\u09df|\u09af\u09bc)েছে|Done)\s*\?\s*$", re.I)
RESULT_TEXT = {"solved": ("✓ সমস্যার সমাধান হয়েছে", "✓ Problem solved"),
               "not_solved": ("✗ সমাধান হয়নি", "✗ Not solved"),
               "new_error": ("⚠ নতুন error এসেছে", "⚠ New error")}
RESULT_ASK = "Result after this solution"  # how the AI reads the button under the solution
MODE_TEXT = {"auto": ("⚡ অটো মোড: সবচেয়ে সম্ভাব্য সমাধান আগে", "⚡ Auto mode: the most likely solution first"),
             "diagnostic": ("🔍 ডায়াগনস্টিক মোড: ধাপে ধাপে কারণ খোঁজা", "🔍 Diagnostic mode: finding the cause step by step")}
ANSWER_TEXT = {"yes": "হ্যাঁ", "no": "না", "unknown": "জানি না / পারছি না",
               "done": "✓ হয়েছে", "problem": "✗ সমস্যা হয়েছে",
               # Test results (generator spec Part 14.1; answer_type "test", other modules only)
               "pass": "✓ PASS", "fail": "✗ FAIL", "inconclusive": "? INCONCLUSIVE",
               "na": "NOT APPLICABLE", "not_tested": "NOT TESTED"}
# The same answers in an English case (G3).
ANSWER_TEXT_EN = {"yes": "Yes", "no": "No", "unknown": "Don't know / can't check",
                  "done": "✓ Done", "problem": "✗ Problem", "pass": "✓ PASS", "fail": "✗ FAIL",
                  "inconclusive": "? INCONCLUSIVE", "na": "NOT APPLICABLE", "not_tested": "NOT TESTED"}


def case_lang(case):
    """The case's language: "bn" (Bangla, the default) or "en" (English)."""
    return "en" if (case or {}).get("language") == "en" else "bn"


class AnswerError(Exception):
    """A tap answer that does not fit the question on screen (message safe to show)."""


# ---------- State ----------

def module_of(case):
    """The case's module id (cases made before modules existed are lift cases)."""
    return case.get("module") or modules.DEFAULT


def get_state(case):
    """The case's state; a new case gets one with its module's workflow versions active now."""
    state = db.get_state(case["id"])
    if state is None:
        mod = module_of(case)
        keys = [modules.workflow_key(mod, k) for k in modules.workflow_kinds(mod)]
        versions = {k: w["version"] for k in keys if (w := db.active_workflow(k))}
        state = {"case_id": case["id"], "versions": versions, "workflow": "", "stage": "confirm",
                 "fault_code": "", "concept_id": "", "tree_id": None, "tree": [],
                 "current": None, "queue": [], "answers": [], "opening_used": 0,
                 "mode": "diagnostic"}
        db.save_state(state)
    return state


def card(state):
    """The asks on the screen now: one, or up to CARD_MAX facts that are needed together. The AI
    says so (with_previous). Older saved questions do not have that mark: facts and readings among
    them go together, and so do checks with the machine switched off. A repair step is always alone."""
    if not state["current"]:
        return []
    if is_solution(state):
        return [state["current"]] + state["queue"]
    asks = [state["current"]]
    if state["stage"] == "repair" or asks[0]["answer_type"] not in CARD_TYPES:
        return asks
    off = lambda a: bool(_POWER_OFF.search(a["text"]) or _STOPPED.search(a["text"]))
    both = lambda a: off(a) and bool(_POWER_ON.search(a["text"]))  # "engine stopped, give a start command": alone
    same = lambda a, b: off(a) == off(b) and not both(a) and not both(b)
    for a in state["queue"]:
        joined = a.get("with_previous", same(a, asks[-1]))
        text = " ".join(x["text"] for x in asks + [a])
        if (len(asks) == CARD_MAX or a["answer_type"] not in CARD_TYPES or not joined
                or (_POWER_OFF.search(text) and _POWER_ON.search(text))):
            break
        asks.append(a)
    return asks


def is_solution(state):
    """Is the solution card on the screen? Its last ask is always the test after the repair."""
    return bool(state["current"] and state["current"].get("solution"))


def _only_lockout(text):
    """The step is the lockout itself, without work on a part in the same step."""
    return bool(re.search(r"lock(ed)?[ -]?out|\block (ও|and|&) tag", text, re.I) and not _UNLOCK.search(text)
                and not _HANDS_ON.search(_LOCK_WORDS.sub("", text)))


def _as_solution(case, asks):
    """The AI's repair steps as a solution card. The app itself sees to it that the lockout is a step of
    its own before the first step that needs the power off (lock: the steps after it stay closed on the
    phone until it is done), and that there is a test at the end."""
    lang = case_lang(case)
    blank = {"answer_type": "done", "with_previous": True, "options": [], "unit": "", "min": "", "max": "",
             "call_if": "if_no", "why": "", "how": "", "cause_ids": []}
    steps = [dict(a, text=_DONE_ASKED.sub("", a["text"]),
                  answer_type=a["answer_type"] if a["answer_type"] in STEP_TYPES else "done")
             for a in asks if a["answer_type"] != "verify"]
    engine = module_of(case) != modules.DEFAULT  # a stopped engine must not be started by somebody else either
    off = lambda a: _only_lockout(a["text"]) or (
        (_LOCKOUT.search(a["text"]) or _HANDS_ON.search(a["text"]) or (engine and _STOPPED.search(a["text"])))
        and not _UNLOCK.search(a["text"]) and (re.search("lock", a["text"], re.I) or not _RESTART.search(a["text"])))
    first = next((i for i, a in enumerate(steps) if off(a)), None)
    if first is not None and first + 1 < len(steps) and _MOVE_CAR.search(steps[first]["text"]) and _only_lockout(steps[first + 1]["text"]):
        first += 1
    if first is not None:
        if not _only_lockout(steps[first]["text"]):  # it already does the work: lock out before it
            text = (t("Main power বন্ধ করে lockout / tagout করুন, তারপর meter দিয়ে voltage শূন্য নিশ্চিত করুন।",
                      "Switch off the main power, lock out and tag out, then check with a meter that the voltage is zero.", lang)
                    if not engine else
                    t("ইঞ্জিন বন্ধ, controller OFF ও battery খুলে lockout করুন; বৈদ্যুতিক কাজে mains ও load আলাদা করে voltage শূন্য নিশ্চিত করুন।",
                      "Stop the engine, controller OFF, disconnect the battery and lock out; for electrical work also isolate mains and load and check that the voltage is zero.", lang))
            steps.insert(first, dict(blank, text=text))
        steps[first] = dict(steps[first], lock=True)
    test = next((a for a in asks if a["answer_type"] == "verify"), None) or dict(
        blank, answer_type="verify", text=t("যন্ত্রটি স্বাভাবিকভাবে চালিয়ে দেখুন সমস্যাটি আবার আসে কিনা।",
                                            "Run the machine normally and see whether the problem comes back.", lang))
    return [dict(a, solution=True) for a in steps + [test]]


def attempts(case_id, all_modes=False):
    """How many solutions did not work for the error the case is about now. Each mode has its own
    tries: they start again when the mode changes (all_modes: count them all)."""
    n = 0
    for e in db.list_evidence(case_id):
        if e["kind"] == "result":
            n = 0 if e["text"] == "new_error" else n + (e["text"] == "not_solved")
        elif e["kind"] == "mode" and not all_modes:
            n = 0
    return n


def auto_cards(case_id):
    """Auto mode: how many times the AI asked something since the last solution (or since Auto began)."""
    n = 0
    for m in reversed(db.get_messages(case_id)):
        meta = m["meta"] or {}
        if meta.get("solution") or meta.get("mode") or meta.get("result"):
            break
        n += bool(m["role"] == "assistant" and not m["hidden"] and not m["local"] and meta.get("ask"))
    return n


def _went_wrong(state):
    """The steps of the solution that just failed which the technician marked "Problem" or FAIL."""
    if not any(a["q"] == RESULT_ASK for a in state["answers"]):
        return []
    bad = {words[k] for words in (ANSWER_TEXT, ANSWER_TEXT_EN) for k in ("problem", "fail")}
    return [a["q"] for a in state["answers"] if a["a"] in bad]


def _question_text(asks):
    """The questions as plain text (read aloud, history, summary)."""
    if asks and asks[0].get("solution"):
        return "\n".join([f"{i}. {a['text']}" for i, a in enumerate(asks[:-1], 1)] + [f"→ {asks[-1]['text']}"])
    if len(asks) == 1:
        return asks[0]["text"]
    return "\n".join(f"{i}. {a['text']}" for i, a in enumerate(asks, 1))


def _screen(state, say="", likely=()):
    """What the app draws under a message: the questions, and with a card its text without them."""
    asks = card(state)
    meta = {"stage": state["stage"]}
    if asks:
        meta["ask"] = asks[0]
    if len(asks) > 1:
        meta["asks"] = asks
    if is_solution(state):
        meta |= {"asks": asks, "solution": True}
    if meta.get("asks") or likely:
        meta |= {"say": say, "likely": list(likely)}
    return meta


def shown_meta(meta):
    """The part of a message's meta that the phone gets."""
    return {k: meta.get(k) for k in ("ask", "asks", "say", "likely", "answers", "card", "stage", "solution", "result",
                                     "mode", "guess")}


def system_text(case, state):
    """The AI's instructions (of the case's module) with the workflow versions this case
    started with."""
    texts = {}
    for key, version in (state["versions"] or {}).items():
        w = db.get_workflow(key, version)
        if w:
            texts[key.split("/")[-1]] = w["body"]  # "generator/rules" -> "rules"
    return prompts.diagnosis_system(texts, module_of(case))


def _slug(text):
    return "-".join(re.findall(r"[a-z0-9]+", text.lower()))[:60]


def _adopt_problem(case, state, problem_id, evidence, replace=False):
    """A known problem without a fault code (recognised by the quick check): start from its
    saved tree, like a fault code. Returns the problem's name for the state note.
    replace: the case has a fault entry whose fault has no saved tree yet; the problem's tree is
    used instead (see handle_message)."""
    names = db.problem_names(modules.problem_prefix(module_of(case)))
    if (not problem_id or problem_id not in names or state["tree"]
            or (state["concept_id"] and not replace)):
        return None
    saved = db.active_tree(problem_id)
    if not saved:
        return None
    state["concept_id"], state["tree_id"] = problem_id, saved["id"]
    state["tree"] = [dict(c, status="open") for c in saved["causes"]]
    evidence.append(("cause", f"Started from saved tree v{saved['version']} for problem '{names[problem_id]}'"))
    return names[problem_id]


def _alarm_as_problem(case, code):
    """Is this code handled like a problem without a code (saved under its name)? Yes when the
    machine's fault lists do not have it and it is not a lift: a generator's lists come from its
    part manuals (controller, AVR) and never cover every alarm, so an engine alarm named in words
    ("Over Crank") must still get a saved tree (scan of 16 Dec: once a part manual matched, such
    alarms lost it). A lift keeps "not in the list" (a misread E-code)."""
    ids = manuals.case_ids(case)
    if knowledge.find_fault(ids, code):
        return False
    return module_of(case) != modules.DEFAULT or not knowledge.fault_codes(ids)


def _adopt_fault(case, state, code, evidence):
    """First fault code of the case: remember it and start from the saved tree for its fault.

    Returns the manual entry for the state note (or None). Evidence lines go into `evidence`
    and are stored only after the AI answered (a failed turn is simply sent again)."""
    if not code or state["fault_code"]:
        return None
    state["fault_code"] = knowledge.normalize_code(code)
    entry = knowledge.find_fault(manuals.case_ids(case), code)
    if not entry and _alarm_as_problem(case, code):
        # Not in this machine's fault lists (a generator without its controller's manual, or an
        # alarm its lists do not have): an alarm named in words ("Low oil pressure") is treated as
        # a problem, so it gets a saved tree and the next case of it starts the same way (gap
        # found in the 15 Dec test).
        concept = modules.problem_prefix(module_of(case)) + _slug(code)
        saved = db.active_tree(concept)
        if saved and not state["tree"]:
            state["concept_id"], state["tree_id"] = concept, saved["id"]
            state["tree"] = [dict(c, status="open") for c in saved["causes"]]
            evidence.append(("cause", f"Started from saved tree v{saved['version']} for alarm '{code}'"))
        return {"code": state["fault_code"], "missing": True, "no_list": True}
    if not entry:
        return {"code": state["fault_code"], "missing": True}
    state["concept_id"] = entry.get("concept_id") or ""
    saved = db.active_tree(state["concept_id"]) if state["concept_id"] else None
    if saved and not state["tree"]:
        state["tree_id"] = saved["id"]
        state["tree"] = [dict(c, status="open") for c in saved["causes"]]
        evidence.append(("cause", f"Started from saved tree v{saved['version']} for {state['concept_id']}"))
    return entry


# ---------- The note the AI sees before each reply ----------

def _tree_lines(tree):
    lines = []
    for c in tree:
        indent = "    " if c.get("parent") else "  "
        lines.append(f"{indent}{c['id']} [{c.get('status', 'open')}] {c['cause']} "
                     f"(source: {c.get('source', '')}; check: {c.get('check', '')})")
    return "\n".join(lines)


def _ask_line(a):
    return f"{a['text']} ({a['answer_type']})"


def project_history(case):
    """Short lines about the project's earlier cases (client's stage 01: check previous cases)."""
    rows = db.project_cases(case.get("site"), exclude_case_id=case["id"], module=module_of(case))
    if case.get("unit_id"):  # this machine's own cases are listed separately (unit_history)
        rows = [r for r in rows if r.get("unit_id") != case["unit_id"]]
    return _case_lines(rows)


def unit_history(case):
    """Short lines about this machine's earlier cases (generator spec Part 3.2: every generator
    has its own technical history)."""
    if not case.get("unit_id"):
        return []
    return _case_lines(db.unit_cases(module_of(case), case["unit_id"], exclude_case_id=case["id"]))


def unit_record_lines(case):
    """The machine's record for the AI: what is known (form or technician report) and which
    important fields are still empty."""
    unit = db.get_unit(module_of(case), case["unit_id"]) if case.get("unit_id") else None
    units = modules.units(module_of(case))
    if units and not unit:  # the number is optional (Nahid, 22 Dec)
        return [f"No {units['label']} was given, so this machine has no record and no known history: its "
                "make, models, ratings and fuel are unknown. Ask for one of them (or a photo of the "
                "nameplate) only when this problem needs it; never ask for the number itself. Put what the "
                "technician says about the machine in recorded, and leave record_updates empty."]
    if not unit:
        return []
    labels = modules.field_labels(module_of(case))
    label = (modules.units(module_of(case)) or {}).get("label", "Machine")
    lines = [f"Record of this generator ({label} {unit['unit_id']}"
             + (f", {unit['name']}" if unit["name"] else "") + "), field key = value:"]
    for key, item in unit["record"].items():
        src = "office record" if item.get("source") == "form" else "technician report"
        lines.append(f"  {key} ({labels.get(key, key)}) = {item['value']} [{src}]")
    if not unit["record"]:
        lines.append("  (empty)")
    important = [f"{k} ({labels[k]})" for g in modules.record_fields(module_of(case)) for f in g["fields"]
                 if f.get("important") and (k := f["key"]) not in unit["record"]]
    if important:
        lines.append("Not known yet (ask only when this problem needs it): " + "; ".join(important))
    lines.append("When the technician states a fact for an empty field (or a photo of a nameplate "
                 "clearly shows it), put it in record_updates with the field key.")
    return lines


def part_manual_lines(case, state):
    """G7: the manuals of this machine's parts (they follow its record). Each one is announced
    once, with its table of contents, when it becomes available (from the record at the start or
    after the technician names a part's model); evidence remembers what was announced."""
    parts = manuals.case_ids(case)[1:]
    if not parts:
        return []
    # Announced = in a note the AI already answered (notes are stored only after a reply).
    sent = " ".join(b.get("text", "") for m in db.get_messages(case["id"]) if m["role"] == "system"
                    for b in m["api_content"] if isinstance(b, dict))
    new = [i for i in parts if f"[part manual {i}]" not in sent]
    lines = []
    for i in new:
        eq = manuals.get_equipment(i) or {}
        lines.append(f"[part manual {i}] Manual for this machine's {eq.get('component') or 'work: an extra document'} "
                     f"({eq.get('name', i)}), searched by search_manual scope \"this\":")
        lines += ["  " + line for line in manuals.manual_map(i).splitlines()]
    if parts and not new:
        lines.append("Manuals of this machine's parts: "
                     + "; ".join((manuals.get_equipment(i) or {}).get("name", i) for i in parts) + ".")
    return lines


def maintenance_lines(case):
    """M5: this machine's overdue and soon-due maintenance (a clue: an overdue fuel filter, old
    oil), from its schedule and service log. Only what is due; nothing when there is no schedule."""
    unit = db.get_unit(module_of(case), case["unit_id"]) if case.get("unit_id") else None
    if not unit:
        return []
    items = maintenance.due_list(module_of(case), unit)
    if not items:
        return []
    late = [i for i in items if i["status"] in ("overdue", "soon")]
    never = sum(i["status"] in ("never", "unknown") for i in items)
    src = "; ".join(sorted({f"{i['schedule_title']} [{'client policy' if i['policy'] else 'maker'}, "
                            f"{'verified' if i['schedule_status'] == 'verified' else 'needs review'}]"
                            for i in items}))
    lines = [f"Maintenance of this generator (schedule: {src}):"]
    lines += [f"  {i['status'].upper()}: {i['item']} ({i['operation']})"
              + (f", next at {i['next_hours']:g} h" if i["next_hours"] else "")
              + (f", by {i['next_date']}" if i["next_date"] else "") for i in late]
    if never:
        lines.append(f"  Not known when {never} scheduled tasks are due (no service, or no hour "
                     "reading, recorded).")
    if not late and not never:
        lines.append("  Nothing overdue.")
    return lines


def _case_lines(rows):
    lines = []
    for p in rows:
        st = db.get_state(p["id"]) or {}
        found = [c["cause"] for c in st.get("tree") or [] if c.get("status") in CAUSE_FOUND]
        result = {"yes": "solved", "partly": "partly solved", "no": "not solved"}.get(
            p.get("fixed") or "", "no feedback" if p["status"] == "closed" else "still open")
        parts = [f"{p['created_at'][:10]}", p["equipment_name"],
                 f"fault {st['fault_code']}" if st.get("fault_code") else "",
                 f"cause found: {'; '.join(found)}" if found else "", result,
                 f"technician's real cause: {p['real_cause']}" if p.get("real_cause") else ""]
        line = " | ".join(x for x in parts if x)
        if p.get("summary"):
            line += " | summary: " + " ".join(p["summary"].split())[:400]
        lines.append("  - " + line)
    return lines


def experience_lines(concept_id, word="lift"):
    """What earlier finished cases of this fault found (Experience table), for ranking causes."""
    rows = db.list_experience(concept_id) if concept_id else []
    if not rows:
        return []
    solved = sum(1 for r in rows if r["result"] == "yes")
    found = {}
    for r in rows:
        for c in r["causes"]:
            n = found.setdefault(c["cause"], [0, 0])
            n[0] += 1
            n[1] += r["result"] == "yes"
    lines = [f"Experience: {len(rows)} finished cases of this fault on any {word} ({solved} solved)."]
    if found:
        top = sorted(found.items(), key=lambda kv: (-kv[1][1], -kv[1][0]))[:6]
        lines.append("  Causes found: " + "; ".join(f"{k} ({n} cases, {s} solved)" for k, (n, s) in top))
    real = [r for r in rows if r["real_cause"]][:5]
    if real:
        lines.append("  Technicians' real causes: " + "; ".join(
            f"\"{r['real_cause'][:120]}\"" + (f" (= {r['real_cause_id']})" if r["real_cause_id"] else "")
            for r in real))
    lines.append("  Rank causes that were really the cause in earlier cases higher.")
    return lines


_ASKED_INTERNET = re.compile(r"internet|ইন্টারনেট|ইন্টারনেটে|online|অনলাইন|google|গুগল|web", re.I)


def internet_allowed(case, state, last_text=""):
    """(allowed, why): the client's last-resort rule for internet search."""
    if not config.INTERNET_SEARCH:
        return False, "internet search is switched off"
    if not sites.allowed(module_of(case)):
        return False, "there are no approved websites"
    used = sum(1 for e in db.list_evidence(case["id"]) if e["kind"] == "internet")
    if used >= config.INTERNET_USES_PER_CASE:
        return False, f"already used {used} times in this case"
    if _ASKED_INTERNET.search(last_text or ""):
        return True, "the technician asked for it"
    main = [c for c in state["tree"] if not c.get("parent")]
    out = [c for c in main if c.get("status") in ("ruled_out", "less_likely")]
    if state["stage"] in ("recovery", "escalate") and main and len(out) >= 0.7 * len(main):
        return True, f"a fix failed and {len(out)} of {len(main)} main causes are ruled out"
    if state["workflow"] == "general" or state["stage"] == "answer":
        return True, "a general question: use it only if the manual and knowledge tables have no answer"
    if modules.get(module_of(case)).get("internet_early"):  # G8, generator spec Part 17.2
        return True, ("only for a fact about this exact machine that its manuals and the knowledge do "
                      "not give, before asking the technician for a document")
    return False, "the last resort: first finish the tree (a failed fix and most causes ruled out)"


def _internet_handler(case, state, last_text):
    def run(args):
        ok, why = internet_allowed(case, state, last_text)
        if not ok:
            return f"Not allowed now ({why}). Use the manual and the knowledge tables."
        ruled_out = [c["cause"] for c in state["tree"] if c.get("status") in ("ruled_out", "less_likely")]
        context = (f"Equipment: {case['equipment_name']}\n"
                   f"Problem: {state['fault_code'] or state['concept_id'] or 'see query'}\n"
                   f"Already ruled out: {'; '.join(ruled_out) or '-'}")
        text, urls, searches = ai.internet_research(args.get("query", ""), context, module_of(case))
        db.add_evidence(case["id"], state["stage"], "internet",
                        f"{args.get('query', '')} ({searches} searches, about {searches} US cents): {text[:1500]}")
        return ("UNVERIFIED (internet, last resort):\n" + text
                + (("\nLinks: " + " ".join(urls)) if urls and "http" not in text else ""))
    return run


def state_note(case, state, fault_entry, first=False, problem=None, last_text=""):
    lines = ["[App state]",
             f"Workflow: {state['workflow'] or 'not chosen yet'}. Stage: {state['stage']}."]
    auto = state["mode"] == "auto"
    tried = 0 if state.get("switched") else attempts(case["id"])
    if auto:
        lines.append(f"Mode: Auto. Solution {min(tried + 1, AUTO_MAX)} of {AUTO_MAX} is next.")
        if not state.get("switched") and auto_cards(case["id"]) >= AUTO_CARDS:
            lines.append(f"You have asked {auto_cards(case['id'])} times without a solution. Give the most probable solution "
                         "now, unless one more answer would really change which solution it is, or it would not be safe without it.")
    else:
        lines.append("Mode: Diagnostic.")
    name = "English" if case_lang(case) == "en" else "Bangla"  # the app's one language setting
    lines.append(f"App language: {name}. Write say, text and why in {name} (simple words, short "
                 "sentences), whatever language the technician writes in or was used earlier in this "
                 "case. The problem tree stays short English.")
    if problem:
        lines.append(f"Known problem (no fault code): {problem}. Use this exact name in problem_name.")
    elif first and not state["fault_code"] and not state["tree"]:
        names = db.problem_names(modules.problem_prefix(module_of(case)))
        if names:
            lines.append("Known problems without a fault code that have a saved tree (if this is "
                         "one of them, use its exact name in problem_name): "
                         + "; ".join(names.values()))
    if first:
        lines += situation.note(case)
        lines += unit_record_lines(case)
        lines += maintenance_lines(case)
        if case.get("unit_id"):
            own = unit_history(case)
            lines.append("Earlier cases of this same generator, newest first (repeat faults, earlier "
                         "repairs; history, not a fact about today's fault):" if own
                         else "No earlier cases of this generator.")
            lines += own
        history = project_history(case)
        lines.append(f"Project: {case.get('site') or '-'}. " + (
            ("Earlier cases of other machines of this project" if case.get("unit_id") else
             "Earlier cases of this project (perhaps of another machine)" if modules.units(module_of(case)) else
             "Earlier cases of this project")
            + ", newest first (use them as evidence; what they found "
            "is history, not a fact about today's fault):" if history
            else "No earlier cases of this project."))
        lines += history
    lines += part_manual_lines(case, state)
    if fault_entry and fault_entry.get("no_list"):
        lines.append(f"Alarm or code {fault_entry['code']}: not in the fault lists of this machine's "
                     "manuals (or there are none yet), so its meaning is not confirmed. Treat it as the problem: give problem_name "
                     "(a short general English name) so its tree is saved; ask for a photo of the "
                     "alarm screen or the manual page only if the meaning matters.")
    elif fault_entry and fault_entry.get("missing"):
        lines.append(f"Fault code {fault_entry['code']} is not in this controller's fault list: "
                     "check the manual, and ask the technician to confirm the code if needed.")
    elif fault_entry:
        lines.append(f"Fault code {fault_entry['code']}, from this controller's manual (page "
                     f"{fault_entry['page']}): \"{fault_entry['description']}\", level "
                     f"{fault_entry['level']}. Causes and solutions in the manual:")
        for c in fault_entry["causes"]:
            sub = f"Subcode {c['subcode']}: " if c["subcode"] else ""
            lines.append(f"  - {sub}{c['cause']} | {c['solution']}")
        if fault_entry.get("concept"):
            lines.append(f"Shared fault name: {fault_entry['concept']} ({fault_entry['category']}).")
    elif state["fault_code"]:
        lines.append(f"Fault code: {state['fault_code']}.")

    if (first or fault_entry) and state["concept_id"]:
        lines += experience_lines(state["concept_id"], modules.word(module_of(case)))
    saved = db.get_tree(state["tree_id"]) if state["tree_id"] else None
    if saved and not state["opening_used"]:
        lines.append(f"Saved tree for this fault or problem: version {saved['version']} (made on "
                     f"{saved['equipment_id']}). Start from it. Its opening questions "
                     + ("(not shown in Auto mode; put one in asks only when you really need it):" if auto else
                        "(the app shows those not answered yet first; give their numbers in opening_answered "
                        "when the technician already answered them):"))
        lines += [f"  {i}. {_ask_line(a)}" for i, a in enumerate(saved["opening"], 1)]
    if state["tree"]:
        lines.append("Problem tree now:")
        lines.append(_tree_lines(state["tree"]))
    elif state["workflow"] in modules.fault_workflows(module_of(case)) or state["fault_code"]:
        lines.append("Problem tree: none yet. Build it in this reply (tree_new) with its general "
                     "opening questions (opening) " + ("together with your solution." if auto else
                                                       "before asking investigation questions."))

    if state["current"]:
        lines.append("On screen, not answered by a tap: " + "; ".join(_ask_line(a) for a in card(state)))
    if is_solution(state):
        lines.append("That is your solution card, not finished yet. When it is still right, give the whole "
                     "solution again (stage repair), without the steps that are done.")
    before = attempts(case["id"], all_modes=True) - tried
    if before:
        lines.append(f"Before the mode was changed, {before} solution(s) did not work for this error (see above): "
                     "never give one of them again.")
    clues = _went_wrong(state)
    if clues:
        lines.append("Marked as a problem or FAIL in the solution that did not work: " + "; ".join(clues) + ". This is the "
                     "best clue there is. Ask first what the technician saw there (one ask: a choice of what usually "
                     "happens at such a step; stage recovery), no solution in this reply. It does not count as a try.")
    elif tried and auto:
        lines.append(f"Solutions that did not work for this error: {tried} of at most {AUTO_MAX} in Auto mode. "
                     "Give the next most probable solution now, for another cause, never the same one again. "
                     "Ask first only when no cause stands out any more, or when a check of the solution found "
                     "something abnormal that its other steps did not deal with: then ask where or what exactly.")
    elif tried:
        lines.append(f"Solutions that did not work for this error: {tried} of at most {ATTEMPTS_MAX}. "
                     + ("Look again at every value and answer so far, change the causes' status, and "
                        "never give the same solution again. When one more check can decide, ask it first "
                        "(stage recovery); otherwise give the next solution." if tried < ATTEMPTS_MAX else
                        "The limit is reached: stage escalate, unless the technician brings new facts."))
    if not auto and tried < ATTEMPTS_MAX:
        lines.append(f"Diagnostic mode has {ATTEMPTS_MAX} solutions of its own, {tried} used"
                     + (" (those of Auto mode do not count)" if before else "") + ": no stage escalate before that. When "
                     "no cause of the tree is left, think again from the symptom (when, where, under which condition), add "
                     "new causes of every kind (mechanical, electrical, settings) in tree_new and check those.")
    if not state["tree"] and any(e["kind"] == "result" and e["text"] == "new_error" for e in db.list_evidence(case["id"])):
        lines.append("A new error appeared after the earlier one of this case. Every value and answer above is still "
                     "true unless a step changed it: use them, do not ask for them again. Build or adopt "
                     "the tree of the new error; also think of what the last repair changed.")
    waiting = _waiting(state)
    if waiting:
        lines.append("Your asks not shown yet: " + "; ".join(_ask_line(a) for a in waiting))
    ok, why = internet_allowed(case, state, last_text)
    lines.append(f"Internet search: {'allowed now' if ok else 'not allowed yet'} ({why}).")
    found = [c["id"] for c in state["tree"] if c.get("status") in CAUSE_FOUND]
    lines.append("Rules now: " + (f"suspected or confirmed cause: {', '.join(found)}."
                                  if found else "no cause suspected or confirmed yet: with a solution, set the most "
                                  "probable cause to suspected in the same reply." if auto else
                                  "no cause suspected or confirmed yet, so no repair steps."))
    return "\n".join(lines)


# ---------- Checking and applying the AI's reply ----------

def _opening(state, reply, lang=None):
    """The fault's standard opening questions, if this reply is where they start; else [].
    lang: the case's language; saved questions written in the other language are translated
    (once; the translation is kept), in the same order."""
    if state["opening_used"] or reply["stage"] in ("emergency", "answer", "escalate"):
        return []  # an emergency gets no questions; a plain question waits until the fault is real
    if state["mode"] == "auto":
        return []  # kept for Diagnostic mode (opening_used stays 0)
    if not state["tree"] and reply["tree_new"]:
        return reply["opening"]  # a new tree: its opening questions are new too
    saved = db.get_tree(state["tree_id"]) if state["tree_id"] else None
    if not saved:
        return []
    if lang and saved.get("lang", "bn") != lang:
        return ai.translate_asks(saved["opening"], lang)
    return saved["opening"]


def _waiting(state):
    """The AI's asks that were planned but not on the screen yet."""
    return state["queue"][max(len(card(state)) - 1, 0):]


def final_asks(state, reply, lang=None):
    """What the technician will be asked, in order: the opening questions not answered yet (shown
    by the app in the saved order, so every case of a fault starts the same way), then the AI's
    own asks. When the AI gives none in the middle of the search, it counts on the ones it planned
    before (the state note lists them): they come next, so the technician is never left without a question."""
    if reply["stage"] == "emergency":
        return []  # emergency instructions only (safety rule): nothing else to answer
    opening = _opening(state, reply, lang)
    done = set(reply["opening_answered"])
    known = {a["text"].strip() for a in opening}
    rest = [a for a in reply["asks"] if a["text"].strip() not in known]  # no question twice
    if not reply["asks"] and reply["stage"] in ("confirm", "investigate", "root_cause"):
        rest = [a for a in _waiting(state) if not a.get("solution")]
    return [a for i, a in enumerate(opening, 1) if i not in done] + rest


# "E42" in the reply, not inside a longer name (engine model "1104D-E44TAG").
_CODE_MENTION = re.compile(r"(?<![A-Za-z0-9-])E\s?-?(\d{1,3})(?![0-9A-Za-z])")


def unknown_codes(equipment_id, state, reply):
    """Fault codes the reply names that are not in this controller's fault table (a misread or
    invented code: the safety rule says this machine's facts come only from its manual)."""
    valid = {knowledge.normalize_code(c["code"]) for c in knowledge.fault_codes(equipment_id)}
    if not any(re.fullmatch(r"E\d+", v) for v in valid):
        # No "E.." code list for this equipment (none at all, or alarm names such as a generator
        # controller's "Low Oil Pressure"): nothing to check "E.." mentions against.
        return []
    reported = {knowledge.normalize_code(c) for c in (state["fault_code"], reply["fault_code"]) if c}
    text = " ".join([reply["say"]] + [a["text"] for a in final_asks(state, reply)])
    named = {f"E{int(m[1]):02d}" for m in _CODE_MENTION.finditer(text)}
    return sorted(named - valid - reported)


def rule_problems(state, reply, equipment_id="", module=None):
    """The owner's rules the reply breaks (an empty list when it is fine)."""
    problems = []
    first_id = equipment_id if isinstance(equipment_id, str) else (equipment_id or [""])[0]
    module = module or (knowledge.equipment_module(first_id) if first_id else modules.DEFAULT)
    fault_wfs, problem_wfs = modules.fault_workflows(module), modules.problem_workflows(module)
    asks = final_asks(state, reply)
    bad_codes = unknown_codes(equipment_id, state, reply) if equipment_id else []
    if bad_codes:
        problems.append(f"{', '.join(bad_codes)} is not a fault code of this controller (not in its "
                        "manual's fault table, or Reserved). Name only codes the manual really lists; "
                        "check the fault table page before naming a code.")
    ids = {c["id"] for c in state["tree"]} | {c["id"] for c in reply["tree_new"]}
    status = {c["id"]: c.get("status", "open") for c in state["tree"]}
    status.update({c["id"]: c["status"] for c in reply["tree_status"]})
    if (reply["workflow"] in fault_wfs and asks and not ids
            and reply["stage"] not in ("emergency", "answer", "escalate")):
        problems.append("Rule 1, problem tree first: the case has no tree. Build it in tree_new "
                        "in this reply, then ask.")
    if reply["stage"] in ("repair", "verify") and not any(s in CAUSE_FOUND for s in status.values()):
        problems.append("Rule 2, root cause before solution: no cause is suspected or confirmed, "
                        "so no repair steps. Investigate first, or mark the cause the evidence "
                        "points to as suspected in tree_status.")
    if reply["stage"] == "emergency" and reply["say"].strip():
        return problems  # never keep an emergency answer waiting for the tree's sake
    if state["concept_id"] and not state["tree"] and reply["tree_new"] and not reply["opening"]:
        problems.append("A new tree for this fault needs its general opening questions (opening).")
    if (reply["workflow"] in problem_wfs and not state["concept_id"]
            and not state["fault_code"] and not state["tree"] and reply["tree_new"]):
        if not reply["problem_name"].strip():
            problems.append("A new tree for a problem without a fault code needs problem_name "
                            "(short general English name), so the next case of it starts the same way.")
        if not reply["opening"]:
            problems.append("A new tree needs its general opening questions (opening).")
    if not reply["say"].strip() and not asks:
        problems.append("The reply gives the technician nothing: add an ask or a short say.")
    elif not asks and reply["workflow"] in fault_wfs and reply["stage"] in (
            "confirm", "investigate", "root_cause", "repair", "recovery"):
        # A case must never stall: in the middle of a diagnosis there is always a next step.
        problems.append(f"Stage {reply['stage']} needs the next ask (the next check, question or "
                        "repair step), so the technician can go on.")
    return problems


def _apply(case, state, reply):
    """Update the state and the evidence from the AI's reply."""
    cid = case["id"]
    asks = final_asks(state, reply, case_lang(case))  # before the tree changes: it decides about the opening
    opening = _opening(state, reply)
    if opening:
        state["opening_used"] = 1
    if reply["stage"] != state["stage"]:
        db.add_evidence(cid, reply["stage"], "stage", f"{state['stage']} -> {reply['stage']}")
    state["workflow"], state["stage"] = reply["workflow"], reply["stage"]
    for item in reply["recorded"]:
        db.add_evidence(cid, state["stage"], "recorded", item)
    _save_record_updates(case, state, reply.get("record_updates") or [])
    for item in reply.get("missing_info") or []:  # G8: the to-do list for manual research
        if item.strip():
            db.add_knowledge_gap(module_of(case), item, _machine_name(case), cid)
            db.add_evidence(cid, state["stage"], "gap", item)

    ids = {c["id"] for c in state["tree"]}
    known = {c["cause"].strip().lower() for c in state["tree"]}
    added = []
    for c in reply["tree_new"]:
        if c["cause"].strip().lower() in known:
            continue  # already in the tree (for example the saved tree sent back)
        c = dict(c, status="open")
        while c["id"] in ids:  # never overwrite a cause: give a repeated id a new one
            c["id"] += "x"
        ids.add(c["id"])
        known.add(c["cause"].strip().lower())
        added.append(c)
        db.add_evidence(cid, state["stage"], "cause", f"added {c['id']}: {c['cause']}")
    state["tree"] += added
    by_id = {c["id"]: c for c in state["tree"]}
    for s in reply["tree_status"]:
        if s["id"] in by_id and by_id[s["id"]].get("status") != s["status"]:
            by_id[s["id"]]["status"] = s["status"]
            db.add_evidence(cid, state["stage"], "cause", f"{s['id']} -> {s['status']}: {s['reason']}")

    # A problem without a fault code is named by the AI; known names reuse their saved tree.
    title = ""
    if (not state["concept_id"] and not state["fault_code"] and reply["problem_name"].strip()
            and reply["workflow"] in modules.problem_workflows(module_of(case))):
        title = reply["problem_name"].strip()
        prefix = modules.problem_prefix(module_of(case))
        known = {v.lower(): k for k, v in db.problem_names(prefix).items()}
        state["concept_id"] = known.get(title.lower()) or prefix + _slug(title)
        saved = db.active_tree(state["concept_id"])
        if saved:
            state["tree_id"] = saved["id"]  # this problem already has its standard start
    elif (not state["concept_id"] and state["fault_code"]
          and _alarm_as_problem(case, state["fault_code"])
          and reply["workflow"] in modules.fault_workflows(module_of(case))):
        # A named alarm on a machine without a fault list: saved like a problem (see _adopt_fault).
        title = reply["problem_name"].strip() or state["fault_code"].title()
        prefix = modules.problem_prefix(module_of(case))
        known = {v.lower(): k for k, v in db.problem_names(prefix).items()}
        state["concept_id"] = (known.get(title.lower()) or
                               prefix + _slug(reply["problem_name"].strip() or state["fault_code"]))
        saved = db.active_tree(state["concept_id"])
        if saved:
            state["tree_id"] = saved["id"]
    elif state["fault_code"]:
        title = (knowledge.find_fault(manuals.case_ids(case), state["fault_code"]) or {}).get("concept", "")

    # The first tree for a fault is saved, so the next case of that fault starts the same way.
    # Its questions are never the steps of a solution (Auto mode gives one in the first reply).
    first_asks = reply["opening"] or ([] if reply["stage"] in ("repair", "verify") else reply["asks"])
    if added and state["concept_id"] and not state["tree_id"] and first_asks:
        causes = [{k: c[k] for k in ("id", "parent", "cause", "source", "check")} for c in state["tree"]]
        state["tree_id"] = db.add_tree(state["concept_id"], case["equipment_id"], "learned",
                                       causes, first_asks, cid, title,
                                       case_lang(case))
        if not state["tree_id"]:  # another case saved one at the same moment: use theirs later
            state["tree_id"] = (db.active_tree(state["concept_id"]) or {}).get("id")

    # A choice without its options cannot be tapped: ask it as text.
    asks = [dict(a, answer_type="text") if a["answer_type"] == "choice" and len(a.get("options") or []) < 2
            else a for a in asks]
    # Finding the cause can need "done" steps too (lock out, disconnect the cable, then measure): a card
    # that ends with a measurement is a check, not a solution.
    kinds = [a["answer_type"] for a in asks]
    if not opening and (reply["stage"] in ("repair", "verify")
                        or (reply["stage"] == "root_cause" and ("verify" in kinds or kinds[-1:] == ["done"]))):
        asks = _as_solution(case, asks)
    else:  # a test after a repair makes no sense outside a solution
        asks = [dict(a, answer_type="done") if a["answer_type"] == "verify" else a for a in asks]
    if state["mode"] == "auto":  # what it needs comes together (card() still keeps power on / off apart)
        asks = asks[:1] + [dict(a, with_previous=True) for a in asks[1:]]
    state["current"] = asks[0] if asks else None
    state["queue"] = asks[1:]
    state["answers"] = []  # sent to the AI with this turn


def _display(case, history, reply, asks):
    """What the screen shows for the AI's reply: (statement, everything as text, page references)."""
    say = reply["say"].strip()
    citations = []
    if say:
        say, citations = ai._page_refs(say, ai._pages_read(case, ai.build_messages(case, history)), [])
    likely = reply.get("likely") or []
    causes = "\n".join([t("সম্ভাব্য কারণ:", "Possible causes:", case_lang(case))] + [f"- {x}" for x in likely]) if likely else ""
    return say, "\n\n".join(p for p in (say, causes, _question_text(asks) if asks else "") if p), citations


def _as_stored(api_msg, hidden=True):
    return {"role": api_msg["role"], "api_content": api_msg["content"], "display_text": "",
            "hidden": hidden}


_BANGLA = re.compile("[\u0980-\u09ff]")


def _in_english(reply):
    """The AI now and then writes Bangla in an English case: translated before the technician sees it.
    When the translation fails the reply stays as it is."""
    for key in ("opening", "asks"):
        if any(_BANGLA.search(str(a)) for a in reply.get(key) or []):
            reply[key] = ai.translate_asks(reply[key], "en")
    texts = [reply["say"], *(reply.get("likely") or [])]
    if any(map(_BANGLA.search, texts)):
        reply["say"], *reply["likely"] = ai.translate_texts(texts, "en")
    return reply


def _ai_turn(case, state, history, new_msgs, fault_entry, evidence=(), problem=None):
    """Call the AI with the new messages and the state note, check the rules, store everything.

    Nothing is stored unless the AI answered. Returns the messages for the screen."""
    first = not any(m["role"] == "assistant" for m in history)  # the case's first AI reply
    last_text = " ".join(m.get("display_text") or "" for m in new_msgs)
    note = {"role": "system", "display_text": "", "hidden": True, "api_content": [{
        "type": "text", "text": state_note(case, state, fault_entry, first, problem, last_text)}]}
    sent = new_msgs + [note]
    system = system_text(case, state)
    handlers = {"search_internet": _internet_handler(case, state, last_text)}
    turn, reply, model, usage = ai.diagnose(case, history + sent, system, handlers)

    problems = rule_problems(state, reply, manuals.case_ids(case), module_of(case))
    tries = 0 if state.get("switched") else attempts(case["id"])
    if state["mode"] == "auto" and tries and reply["stage"] in ("repair", "verify") and _went_wrong(state):
        problems.append("A step of the last solution was marked as a problem or FAIL. Ask what the technician saw there "
                        "first (one ask, stage recovery), no solution yet.")
    if reply["stage"] == "escalate" and state["stage"] != "escalate" and tries < ATTEMPTS_MAX:
        problems.append(f"Too early to give up: {tries} of {ATTEMPTS_MAX} solutions of this mode are used. Look for causes that "
                        "are not in the tree yet (tree_new) and ask the check that decides, or give the next solution. Stage "
                        "escalate only when the technician asked for the report or to stop, or when everything that is "
                        "left is unsafe or needs an authorised specialist: then say so.")
    if problems:
        # One more try with the broken rule named. The first answer and this note stay in the
        # history (hidden): the conversation is only ever added to.
        check = {"role": "user", "display_text": "", "hidden": True, "api_content": [{
            "type": "text", "text": "[App rule check, not from the technician] Your last reply "
            "broke a rule, so the technician did not see it. " + " ".join(problems) + " Reply "
            "again to the technician's last message as if it were your first reply: never mention "
            "this check, a rule or an earlier reply."}]}
        sent += [_as_stored(m) for m in turn] + [check]
        turn, reply, model, usage2 = ai.diagnose(case, history + sent, system, handlers)
        if usage and usage2:
            usage = {k: usage[k] + usage2[k] for k in usage}
        for p in rule_problems(state, reply, manuals.case_ids(case), module_of(case)):
            db.add_evidence(case["id"], state["stage"], "rule", "still broken after a retry: " + p)

    if case_lang(case) == "en" and not config.MOCK_AI:
        reply = _in_english(reply)
    shown = []
    for m in sent:
        mid = db.add_message(case["id"], m["role"], m["api_content"], m["display_text"],
                             photo_count=m.get("photo_count", 0), hidden=m.get("hidden", False),
                             local=m.get("local", False), meta=m.get("meta"))
        if not m.get("hidden"):
            shown.append({"id": mid, "role": m["role"], "text": m["display_text"],
                          "photo_count": m.get("photo_count", 0)} | shown_meta(m.get("meta") or {}))
    for step in turn[:-1]:
        db.add_message(case["id"], step["role"], step["content"], "", hidden=True)
    for kind, text in evidence:
        db.add_evidence(case["id"], state["stage"], kind, text)

    _apply(case, state, reply)
    say, text, citations = _display(case, history + sent + [_as_stored(m) for m in turn], reply, card(state))
    meta = _screen(state, say, reply.get("likely") or [])
    if state["mode"] == "auto" and is_solution(state):
        meta["guess"] = attempts(case["id"]) + 1  # "Likely solution 2"
    mid = db.add_message(case["id"], "assistant", turn[-1]["content"], text, citations,
                         model=model, usage=usage, meta=meta)
    db.save_state(state)
    shown.append({"id": mid, "role": "assistant", "text": text, "citations": citations, "ai": True} | shown_meta(meta))
    return shown


# ---------- Closing a case: experience and learning ----------

def _next_id(causes):
    nums = [int(c["id"][1:]) for c in causes if c["id"][1:].isdigit()]
    return f"c{max(nums, default=0) + 1}"


def _new_tree_version(case, state, extra):
    """Save the fault's newest tree plus the causes in `extra` as a new version (the older ones
    are kept). Returns the new version's causes (with their ids), or None."""
    base = db.active_tree(state["concept_id"]) or db.get_tree(state["tree_id"] or 0)
    if not base:
        return None
    causes = [dict(c) for c in base["causes"]]
    known = {c["cause"].strip().lower() for c in causes}
    added = []
    for c in extra:
        if c["cause"].strip().lower() in known:
            continue
        new = {"id": _next_id(causes), "parent": c.get("parent", "") if c.get("parent") in
               {x["id"] for x in causes} else "", "cause": c["cause"],
               "source": c.get("source") or "experience", "check": c.get("check", "")}
        causes.append(new)
        known.add(c["cause"].strip().lower())
        added.append(new)
    if not added:
        return None
    db.add_tree(state["concept_id"], case["equipment_id"], "learned", causes, base["opening"], case["id"],
                lang=base.get("lang", "bn"))
    db.add_evidence(case["id"], state["stage"], "cause", "new tree version with: "
                    + "; ".join(c["cause"] for c in added))
    return added


def on_close(case):
    """A finished case: record its experience, and teach the fault's tree a cause it found that
    the saved tree did not have (a new tree version; older versions are kept)."""
    state = db.get_state(case["id"])
    if not state:
        return
    found = [{"id": c["id"], "cause": c["cause"], "status": c["status"]}
             for c in state["tree"] if c.get("status") in CAUSE_FOUND]
    done = []
    for e in db.list_evidence(case["id"]):
        if e["kind"] == "result" and e["text"] == "not_solved":
            done = []  # those steps were not the fix
        elif e["kind"] == "answer" and e["text"].endswith((ANSWER_TEXT["done"], ANSWER_TEXT_EN["done"])):
            done.append(e["text"].rsplit(" → ", 1)[0])
    old = db.get_experience(case["id"]) or {}
    db.save_experience({"case_id": case["id"], "concept_id": state["concept_id"],
                        "equipment_id": case["equipment_id"], "fault_code": state["fault_code"],
                        "tree_id": state["tree_id"], "causes": found, "fix": "\n".join(done),
                        "result": old.get("result", ""), "real_cause": old.get("real_cause", ""),
                        "real_cause_id": old.get("real_cause_id", ""), "module": module_of(case)})
    if state["concept_id"] and state["tree_id"]:
        saved = {c["cause"].strip().lower() for c in (db.get_tree(state["tree_id"]) or {}).get("causes", [])}
        new = [c for c in state["tree"] if c.get("status") in CAUSE_FOUND
               and c["cause"].strip().lower() not in saved]
        if new:
            _new_tree_version(case, state, new)


def on_feedback(case, fixed, real_cause):
    """The technician's feedback: solved or not, and the real cause. A real cause that is not in
    the tree is added to it as a new tree version."""
    state = db.get_state(case["id"])
    if not state:
        return
    exp = db.get_experience(case["id"])
    if not exp:
        on_close(case)
        exp = db.get_experience(case["id"]) or {}
    exp.update(result=fixed, real_cause=real_cause, real_cause_id="")
    tree = (db.active_tree(state["concept_id"]) or {}).get("causes") if state["concept_id"] else None
    match = ai.match_real_cause(tree or state["tree"], real_cause, module_of(case)) if (tree or state["tree"]) else None
    if match:
        ids = {c["id"] for c in (tree or state["tree"])}
        if match["match_id"] in ids:
            exp["real_cause_id"] = match["match_id"]
        elif match["new_cause"].strip() and state["concept_id"]:
            added = _new_tree_version(case, state, [{"cause": match["new_cause"].strip(),
                                                     "check": match["check"], "source": "experience"}])
            if added:
                exp["real_cause_id"] = added[0]["id"]
    db.save_experience(exp)
    if fixed == "yes":
        db.forget_knowledge(f"case:{case['id']}")  # the real cause may come after "Problem Solved"
        _learn_knowledge(case, state, exp)


def _machine_name(case):
    """Short make / model text of the case's machine, for the missing information list."""
    unit = db.get_unit(module_of(case), case["unit_id"]) if case.get("unit_id") else None
    if not unit:
        return case["equipment_name"]
    rec = {k: v["value"] for k, v in unit["record"].items()}
    parts = [rec.get(k) for k in ("generator_brand", "engine_brand", "engine_model", "controller_brand",
                                  "controller_model", "avr_model") if rec.get(k)]
    return f"{unit['unit_id']}: " + (" / ".join(parts) or "record empty")


def _save_record_updates(case, state, updates):
    """Facts the technician gave about the machine go into its record as "technician report"
    (G2). A value from the office record form is never overwritten; a different value is kept as
    evidence so a person can check it."""
    unit = db.get_unit(module_of(case), case["unit_id"]) if case.get("unit_id") else None
    if not unit or not updates:
        return
    labels = modules.field_labels(module_of(case))
    new = {}
    for u in updates:
        field, value = u.get("field", ""), " ".join(str(u.get("value", "")).split())
        if field not in labels or not value:
            continue
        old = unit["record"].get(field)
        if old and old.get("source") == "form":
            if old["value"].lower() != value.lower():
                db.add_evidence(case["id"], state["stage"], "recorded",
                                f"Technician says {labels[field]} = {value}, record says {old['value']}")
            continue
        new[field] = value
    if new:
        db.save_unit(module_of(case), unit["unit_id"], values=new, source="technician")
        db.add_evidence(case["id"], state["stage"], "recorded",
                        "Generator record: " + "; ".join(f"{labels[k]} = {v}" for k, v in new.items()))


def _learn_knowledge(case, state, exp):
    """A solved case adds what it learned to the client's knowledge tables: a physical or
    electrical problem row (cause, how it was checked, what fixed it), or an Other Question row."""
    source = f"case:{case['id']}"
    if state["workflow"] in modules.problem_workflows(module_of(case)):
        name = next((t["title"] for t in db.list_trees() if t["concept_id"] == state["concept_id"]
                     and t["title"]), "") or state["concept_id"]
        found = [c for c in state["tree"] if c.get("status") in CAUSE_FOUND]
        cause = exp["real_cause"] or "; ".join(c["cause"] for c in found)
        if name and cause:
            db.save_knowledge(state["workflow"], name, cause, "; ".join(c.get("check", "") for c in found),
                              " / ".join(exp["fix"].splitlines()), source, "", module_of(case))
    elif state["workflow"] == "general":
        msgs = [m for m in db.get_messages(case["id"]) if not m["hidden"] and not m["local"]]
        question = next((m["display_text"] for m in msgs if m["role"] == "user"), "")
        answer = next((m["display_text"] for m in msgs if m["role"] == "assistant"), "")
        if question and answer:
            db.save_knowledge("question", question[:300], "", "", answer[:1500], source, "",
                              module_of(case))


def escalation(case):
    """Draft the manufacturer support email (client's stage 11) from what the case recorded:
    equipment, fault, the technician's messages and answers, causes checked, steps done."""
    state = db.get_state(case["id"]) or {"tree": [], "fault_code": "", "versions": {}}
    eq = manuals.get_equipment(case["equipment_id"]) or {}
    signature = config.ESCALATION_SIGNATURE or "\n".join(
        x for x in ((case.get("technician") or "").strip(), "[please fill in: company and phone]") if x)
    lines = [f"Signature: {signature}",
             f"{'Controller' if module_of(case) == modules.DEFAULT else 'Equipment'}: "
             f"{eq.get('name', case['equipment_name'])} "
             f"(brand {eq.get('brand', '-')}, model {eq.get('model', '-')})",
             f"Date: {case['created_at'][:10]}",
             f"Fault code: {state.get('fault_code') or 'not recorded'}"]
    entry = knowledge.find_fault(manuals.case_ids(case), state["fault_code"]) if state.get("fault_code") else None
    if entry:
        lines.append(f"Manual description of the code: {entry['description']} (level {entry['level']})")
    lines.append("\nWhat the technician reported and answered, in order:")
    for e in db.list_evidence(case["id"]):
        if e["kind"] in ("message", "answer", "recorded"):
            lines.append(f"- {e['text']}")
        elif e["kind"] == "result":
            lines.append(f"- Result after the solution: {RESULT_TEXT[e['text']][1]}")
    groups = {"suspected or confirmed": CAUSE_FOUND, "ruled out": ("ruled_out",),
              "less likely": ("less_likely",), "not checked yet": ("open",)}
    lines.append("\nCauses in the problem tree:")
    for label, statuses in groups.items():
        items = [c["cause"] for c in state["tree"] if c.get("status", "open") in statuses]
        if items:
            lines.append(f"- {label}: " + "; ".join(items))
    fb = next((r for r in db.list_cases_with_feedback() if r["id"] == case["id"]), {})
    if fb.get("fixed"):
        lines.append(f"\nTechnician's feedback: solved = {fb['fixed']}; real cause: "
                     f"{fb.get('real_cause') or '-'}; comments: {fb.get('comments') or '-'}")
    record = "\n".join(lines)
    email = ai.escalation_email(record, module_of(case))
    db.add_evidence(case["id"], state.get("stage", "escalate"), "escalation",
                    f"Manufacturer email drafted: {email['subject']}")
    return dict(email, to=eq.get("support_email", ""))


def _answers_block(state):
    lines = [f"{i}. {a['q']} → {a['a']}" for i, a in enumerate(state["answers"], 1)]
    return "Answers to your questions (tapped):\n" + "\n".join(lines)


# ---------- What the routes call ----------

def _given(case, state, filled):
    """The answers already given on the card on the screen, before it was sent."""
    given = []
    for ask, value in zip(card(state), filled):
        try:
            if value not in (None, ""):
                given.append({"q": ask["text"], "a": _read_answer(ask, value, case_lang(case))[1]})
        except AnswerError:
            pass  # half typed: the question stays open
    return given


def start_mode(case, mode):
    """The mode a new case starts in."""
    state = get_state(case)
    state["mode"] = mode if mode in MODES else "diagnostic"
    db.save_state(state)


def set_mode(case, mode, filled=()):
    """The technician changes the mode. In the middle of a diagnosis the AI goes on in the new mode at
    once, with the answers given so far. Returns the messages for the screen."""
    if mode not in MODES:
        raise AnswerError(t("এই মোডটি নেই।", "There is no such mode."))
    state, lang = get_state(case), case_lang(case)
    if state["mode"] == mode:
        return []
    history = db.get_messages(case["id"])
    current = state["current"] or {}
    going = not current.get("error") and (current or state["answers"] or state["stage"] == "escalate")
    if not going or not any(m["role"] == "assistant" and not m["local"] for m in history):
        # Nothing to go on with: before the first message, after a plain answer, "what is the new error?"
        state["mode"] = mode
        db.save_state(state)
        db.add_evidence(case["id"], state["stage"], "mode", mode)
        return []
    solution, given = is_solution(state), _given(case, state, filled)
    state["answers"] = state["answers"] + given
    text = ("[App, not from the technician] The technician changed to "
            + ("Auto mode: give the most probable solution now." if mode == "auto" else
               "Diagnostic mode: they want the cause found step by step. Ask the checks that prove or rule out the "
               "causes first; do not give the same solution again now.")
            + (" The result of the solution on the screen is not known." if solution else ""))
    new = []
    if given:  # drawn on their card, like handle_answer
        new.append({"role": "user", "api_content": [], "local": True, "meta": {"answers": given, "card": True},
                    "display_text": "\n".join(f"{g['q']} → {g['a']}" for g in given)})
    new.append({"role": "assistant", "api_content": [], "local": True, "meta": {"mode": mode},
                "display_text": MODE_TEXT[mode][lang == "en"]})
    new.append({"role": "user", "display_text": "", "hidden": True, "api_content": [
        {"type": "text", "text": "\n\n".join(([_answers_block(state)] if state["answers"] else []) + [text])}]})
    # Saved only when the AI answered: after an error the case is as it was. "switched": the new
    # mode's tries start at 0 already for this reply (never stored).
    state.update(mode=mode, switched=True)
    evidence = [("answer", f"{g['q']} → {g['a']}") for g in given] + [("mode", mode)]
    return _ai_turn(case, state, history, new, None, evidence)


def handle_message(case, text, photo_blocks, filled=()):
    """A typed or spoken message (with photos). filled: the answers already given on the card on the
    screen (None = not yet). Returns (messages for the screen, off_topic)."""
    state = get_state(case)
    history = db.get_messages(case["id"])
    last_reply = next((m["display_text"] for m in reversed(history)
                       if m["role"] == "assistant" and not m["hidden"]), "")
    mod = module_of(case)
    known = (db.problem_names(modules.problem_prefix(mod))
             if not state["tree"] and not state["fault_code"] else {})
    relevant, code, problem_id = ai.check_message(last_reply, text, known, mod)
    if not relevant:
        return [{"role": "assistant", "text": ai.off_topic_reply(mod, case_lang(case)), "citations": []}], True

    content = list(photo_blocks)
    given = _given(case, state, filled)
    state["answers"] = state["answers"] + given
    if state["answers"]:
        content.append({"type": "text", "text": _answers_block(state)})
    content.append({"type": "text", "text": text or "(photo sent without text)"})
    evidence = [("message", (text or "(photo)")
                 + (f" [{len(photo_blocks)} photo(s)]" if photo_blocks else ""))]
    evidence += [("answer", f"{a['q']} → {a['a']}") for a in given]
    fault_entry = _adopt_fault(case, state, code, evidence)
    # A known problem is also looked for when the code has no fault list entry (a named alarm).
    if not code or (fault_entry or {}).get("no_list"):
        problem = _adopt_problem(case, state, problem_id, evidence)
    elif (mod != modules.DEFAULT and fault_entry and not fault_entry.get("missing")
          and not state["tree"]):
        # A part manual's alarm ("Low Oil Pressure" of a SmartGen controller) whose fault has no
        # saved tree yet, that the quick check knows as a problem with one ("Low oil pressure
        # shutdown"): start from that tree, so the same fault starts the same way on every make.
        problem = _adopt_problem(case, state, problem_id, evidence, replace=True)
    else:
        problem = None
    msg = {"role": "user", "api_content": content, "display_text": text,
           "photo_count": len(photo_blocks), "meta": {"answers": given} if given else None}
    return _ai_turn(case, state, history, [msg], fault_entry, evidence, problem), False


def _should_call(ask, value, queue_left):
    """Must the AI see this answer now, or can the app ask the next question itself?"""
    if value in ("unknown", "problem", "not_tested", "inconclusive", "na") or not queue_left:
        return True
    rule, kind = ask["call_if"], ask["answer_type"]
    if kind == "test":  # if_yes = come back on PASS, if_no = come back on FAIL
        return rule == "always" or (rule == "if_yes" and value == "pass") or (rule == "if_no" and value == "fail")
    if kind == "yes_no":
        return rule == "always" or (rule == "if_yes" and value == "yes") or (rule == "if_no" and value == "no")
    if kind == "number":
        try:
            low, high = float(ask["min"]), float(ask["max"])
        except ValueError:
            return True  # no known healthy range: the AI must judge the reading
        return rule != "if_outside" or not low <= float(value) <= high
    if kind == "done":
        return rule == "always"
    return True


def set_language(case, lang):
    """The case follows the app's language. Questions not answered yet are shown in it."""
    if case_lang(case) == lang:
        return
    cid, state = case["id"], db.get_state(case["id"])
    db.set_case_language(cid, lang)
    db.add_evidence(cid, (state or {}).get("stage", "confirm"), "language", f"language -> {lang}")
    if not state or not state["current"]:
        return
    old = [state["current"]] + state["queue"]
    new = ai.translate_asks(old, lang)
    # The translation can take a few seconds: only change what is still waiting.
    state = db.get_state(cid)
    if state["current"] and [state["current"]] + state["queue"] == old:
        state["current"], state["queue"] = new[0], new[1:]
        db.save_state(state)
        db.translate_shown_asks(cid, old, new)


def _read_answer(ask, value, lang):
    """(value, text to show) of a tapped, typed or spoken answer; AnswerError when it does not fit."""
    kind, value = ask["answer_type"], str(value).strip()
    names = ANSWER_TEXT_EN if lang == "en" else ANSWER_TEXT
    if value == "unknown":
        return value, names[value]
    allowed = {"yes_no": ("yes", "no"), "done": ("done", "problem"),
               "test": ("pass", "fail", "inconclusive", "na", "not_tested")}
    if kind == "number":
        number = i18n.number(value)  # digits of any language, also "২৩০ ভোল্ট" from the microphone
        if number is None:
            raise AnswerError(t("একটি সংখ্যা লিখুন বা বলুন, যেমন ২৩০।", "Type or say one number, for example 230."))
        value = str(number).removesuffix(".0")
        return value, f"{value} {ask['unit']}".strip()
    if value.lower() in allowed.get(kind, ()):
        return value.lower(), names[value.lower()]
    options = ask.get("options") or []
    if kind == "choice" and value.isdigit() and int(value) < len(options):
        return value, options[int(value)]
    if kind == "text" and value:
        return value[:500], value[:500]
    raise AnswerError(t("এই উত্তরটি এই প্রশ্নের জন্য নয়।", "This answer does not fit the question."))


def handle_answer(case, values):
    """The answers to the asks on the screen (one value, or a list for a card). Returns the
    messages for the screen."""
    state = get_state(case)
    values = values if isinstance(values, list) else [values]
    asks = card(state)[:len(values)]
    if is_solution(state):  # its three buttons: handle_result
        raise AnswerError(t("সমাধানের নিচের তিনটি বাটনের একটি চাপুন।", "Press one of the three buttons under the solution."))
    if not asks:
        raise AnswerError(t("এখন কোনো প্রশ্নের উত্তর বাকি নেই।", "No question is waiting for an answer."))
    if len(asks) != len(values):
        raise AnswerError(t("এই উত্তরটি এই প্রশ্নের জন্য নয়।", "This answer does not fit the question."))
    read = [_read_answer(a, v, case_lang(case)) for a, v in zip(asks, values)]  # all fit, or nothing is saved

    cid = case["id"]
    given = [{"q": a["text"], "a": shown} for a, (_, shown) in zip(asks, read)]
    text = given[0]["a"] if len(given) == 1 else "\n".join(f"{i}. {g['q']} → {g['a']}" for i, g in enumerate(given, 1))
    meta = {"answers": given, "card": True} if len(given) > 1 else None
    out = [{"id": db.add_message(cid, "user", [], text, local=True, meta=meta), "role": "user", "text": text}
           | shown_meta(meta or {})]
    for g in given:
        db.add_evidence(cid, state["stage"], "answer", f"{g['q']} → {g['a']}")
    state["answers"] += given
    state["queue"] = state["queue"][len(asks) - 1:]

    if not any(_should_call(a, value, state["queue"]) for a, (value, _) in zip(asks, read)):
        state["current"] = state["queue"].pop(0)
        db.save_state(state)
        text, meta = _question_text(card(state)), _screen(state)
        mid = db.add_message(cid, "assistant", [], text, local=True, meta=meta)
        return out + [{"id": mid, "role": "assistant", "text": text} | shown_meta(meta)]

    # The AI must see the answers. Save them first: if the AI call fails, nothing is lost and
    # "continue" (the retry button) sends them again.
    state["current"] = None  # the AI plans the next asks; the old list is in the note
    db.save_state(state)
    return out + continue_case(case)


def handle_result(case, result, values=()):
    """A button of the solution card: solved, not_solved or new_error. values: the answer of each step
    (None = not marked). Returns (messages for the screen, solved)."""
    state, cid, lang = get_state(case), case["id"], case_lang(case)
    if result not in RESULT_TEXT or not is_solution(state):
        raise AnswerError(t("এখন কোনো সমাধান পর্দায় নেই।", "There is no solution on the screen now."))
    given, told, asked = [], [], card(state)
    for i, ask in enumerate(asked[:-1]):
        value = values[i] if i < len(values) else None
        try:
            answer = {"q": ask["text"], "a": _read_answer(ask, value, lang)[1]} if value not in (None, "") else None
        except AnswerError:
            answer = None  # half typed
        given += [answer] if answer else []
        told.append(answer or {"q": ask["text"], "a": "(not marked as done)"})
    for g in given:
        db.add_evidence(cid, state["stage"], "answer", f"{g['q']} → {g['a']}")
    db.add_evidence(cid, state["stage"], "result", result)
    tried = attempts(cid)
    label = RESULT_TEXT[result][lang == "en"]
    text = "\n".join([f"{g['q']} → {g['a']}" for g in given] + [label])
    meta = {"answers": given, "card": True, "result": result}
    out = [{"id": db.add_message(cid, "user", [], text, local=True, meta=meta), "role": "user", "text": text} | shown_meta(meta)]
    outcome = {"solved": "Problem solved", "not_solved": f"Not solved ({tried} of {AUTO_MAX if state['mode'] == 'auto' else ATTEMPTS_MAX})",
               "new_error": "A new error appeared"}[result]
    told.append({"q": RESULT_ASK, "a": outcome})
    state.update(current=None, queue=[], answers=told)

    auto = state["mode"] == "auto"
    if result == "not_solved" and auto:
        # The guess was wrong, unless a step of it could not be done: the next one needs another cause.
        if not _went_wrong(state):
            about = {i for a in asked for i in a.get("cause_ids") or []}
            for c in state["tree"]:
                if c.get("status") == "suspected" and (not about or c["id"] in about):
                    c["status"] = "less_likely"
                    db.add_evidence(cid, state["stage"], "cause", f"{c['id']} -> less_likely: its solution did not work")
        if tried >= AUTO_MAX:
            state["mode"] = "diagnostic"
            db.save_state(state)
            db.add_evidence(cid, state["stage"], "mode", "diagnostic")
            text = t(f"{AUTO_MAX}টি সম্ভাব্য সমাধানে কাজ হয়নি। এখন ডায়াগনস্টিক মোড: ধাপে ধাপে কারণ খোঁজা হবে।",
                     f"{AUTO_MAX} likely solutions did not work. Now Diagnostic mode: finding the cause step by step.", lang)
            meta = {"mode": "diagnostic"}
            out.append({"id": db.add_message(cid, "assistant", [], text, local=True, meta=meta),
                        "role": "assistant", "text": text} | shown_meta(meta))
            return out + continue_case(case), False

    if result == "not_solved" and tried < ATTEMPTS_MAX:
        db.save_state(state)  # kept when the AI call fails: the retry button sends it again
        return out + continue_case(case), False

    def say(text, meta):
        mid = db.add_message(cid, "assistant", [], text, local=True, meta=meta)
        out.append({"id": mid, "role": "assistant", "text": text} | shown_meta(meta))

    if result == "new_error":
        # The diagnosis starts again; the chat, the values and the machine's record stay.
        ask = {"text": t("নতুন error code ও subcode কত? Code না থাকলে কী হচ্ছে লিখুন।",
                         "What is the new error code and subcode? Without a code, describe what happens.", lang),
               "answer_type": "text", "with_previous": False, "options": [], "unit": "", "min": "", "max": "",
               "call_if": "always", "why": "", "how": "", "cause_ids": [], "error": True}
        state.update(current=ask, stage="confirm", workflow="", fault_code="", concept_id="", tree_id=None,
                     tree=[], opening_used=0)
        say(ask["text"], _screen(state))
    else:
        # No AI call: the AI reads the result when the case goes on.
        db.add_message(cid, "user", [{"type": "text", "text": _answers_block(state)}], "", hidden=True)
        state["answers"] = []
        if result == "not_solved":
            state["stage"] = "escalate"
            say(t(f"{ATTEMPTS_MAX}টি সমাধানেও কাজ হয়নি। সব মাপ ও পরীক্ষার রিপোর্ট তৈরি আছে: নিচের বাটন থেকে "
                  "manufacturer-কে ইমেইল বা মেসেজে পাঠান।",
                  f"{ATTEMPTS_MAX} solutions did not work. The report with every value and check is ready: send it to the "
                  "manufacturer by email or message with the buttons below.", lang), {"stage": "escalate"})
        else:
            state["stage"] = "verify"
    db.save_state(state)
    return out, result == "solved"


def continue_case(case):
    """Send the tap answers that are waiting to the AI (after a tap, or the retry button)."""
    state = get_state(case)
    if not state["answers"] or state["current"]:
        raise AnswerError(t("পাঠানোর মতো কোনো উত্তর বাকি নেই।", "There is no answer left to send."))
    msg = {"role": "user", "display_text": "", "hidden": True,
           "api_content": [{"type": "text", "text": _answers_block(state)}]}
    return _ai_turn(case, state, db.get_messages(case["id"]), [msg], None)
