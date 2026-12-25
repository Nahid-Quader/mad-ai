"""What the elevator's situation is when a case starts (client's "New Function: Elevator Selection &
History Flow", Milestone 7 part 3): asked on its own screen before the chat, kept with the case
(cases.situation, JSON) and given to the AI, the report and the manufacturer email.

Only for modules with "start_situation" in their module.json. "" = skipped with "Go to chat".
"""

import json

from .i18n import t

KINDS = {"new_installation": ("নতুন ইনস্টলেশন", "New installation"),
         "first_time": ("চালু লিফট, সমস্যাটি প্রথমবার", "Running elevator, first-time issue"),
         "after_other": ("চালু লিফট, অন্য error ঠিক করার সময় নতুন সমস্যা",
                         "Running elevator, new problem while solving another error")}
EARLIER_MAX = 5

# What each situation means for the diagnosis (for the AI, in its state note).
_MEANING = {
    "new_installation": "This elevator is a new installation that has not yet run normally. Nothing in it is proven: think "
                        "first of wiring and phase order, encoder direction, motor data and other parameters not set, tuning "
                        "not done and a safety chain that is not complete, before worn or dirty parts.",
    "first_time": "This elevator was running normally and has this problem for the first time.",
    "after_other": "This problem appeared while other errors were being solved. The parameter changes made for them are "
                   "among the first suspects: look up in this controller's manual what each one does, and ask for the "
                   "value now and before when that is not given. Do not have a value set back before you know that the "
                   "earlier error does not return."}


def clean(given):
    """The situation from the app as it is stored: {} when nothing (or nothing usable) was chosen."""
    if not isinstance(given, dict) or given.get("kind") not in KINDS:
        return {}
    text = lambda v, n: " ".join(str(v or "").split())[:n]  # noqa: E731
    out = {"kind": given["kind"], "current": text(given.get("current"), 300)}
    if out["kind"] == "after_other":
        rows = given.get("earlier") if isinstance(given.get("earlier"), list) else []
        out["earlier"] = [{"error": text(r.get("error"), 200), "changes": text(r.get("changes"), 500)}
                          for r in rows[:EARLIER_MAX] if isinstance(r, dict) and text(r.get("error"), 200)]
    return out


def of(case):
    try:
        return clean(json.loads(case.get("situation") or "{}"))
    except ValueError:
        return {}


def lines(case, lang=None):
    """The situation as short lines for people: [] when there is none."""
    s = of(case)
    if not s:
        return []
    none = t("লেখা নেই", "not given", lang)
    return [t(*KINDS[s["kind"]], lang)] + [
        f"{t('আগের error', 'Earlier error', lang)} {i}: {r['error']} → {t('parameter পরিবর্তন', 'parameter changes', lang)}: {r['changes'] or none}"
        for i, r in enumerate(s.get("earlier", []), 1)]


def note(case):
    """The lines for the AI's first state note."""
    s = of(case)
    if not s:
        return []
    out = ["Situation chosen by the technician before the chat: " + _MEANING[s["kind"]]]
    if s.get("earlier"):
        out.append("The earlier errors, oldest first, as the technician wrote them (reports, not measured; do not ask for them again):")
        out += [f"  {i}. {r['error']} | parameter changes that solved it: {r['changes'] or 'not given'}"
                for i, r in enumerate(s["earlier"], 1)]
        out.append("Today's problem is the current one in the message, not these earlier errors.")
    return out
