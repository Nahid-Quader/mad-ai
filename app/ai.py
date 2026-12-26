"""Calls to the AI: one diagnosis turn, and the end-of-case summary."""

import copy
import functools
import json
import re

import anthropic

from . import config, knowledge, manuals, modules, prompts, sites, situation
from .i18n import t

_client = None

# Models that accept the server-side refusal fallback (re-runs a declined request on another model).
_FALLBACK_MODELS = ("claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5",
                    "claude-fable-5-1", "claude-fable-5-2")


class AIError(Exception):
    """An error with a message that is safe to show to the technician."""


def client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


# The AI looks things up in the manual with these two tools instead of getting the whole
# manual (a 300-page manual in every request costs far too much). Fixed list: changing it
# breaks prompt caching.
TOOLS = [
    {
        "name": "search_manual",
        "description": (
            "Keyword search over every page of this equipment's manual(s). The manuals are in "
            "English, so search in English: translate the technician's words into the terms a "
            "manual would use, and include exact fault codes, subcodes, parameter names and "
            "terminal names (for example: 'E22 leveling signal door zone sensor'). Add synonyms "
            "and spelling variants. Returns up to 8 pages, best first, each with its section "
            "and a short snippet. Then use read_pages to read the pages you need. scope \"this\": "
            "this equipment's manual(s), always first. scope \"other\": the manuals of OTHER "
            "controllers, only when this manual does not cover the problem: what they say is an "
            "idea to check (Hypothesis), never a fact about this machine (its parameter numbers, "
            "terminals and codes do not apply here)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "English keywords"},
                           "scope": {"type": "string", "enum": ["this", "other"]}},
            "required": ["query", "scope"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "read_pages",
        "description": (
            "Read the full text of up to 6 pages of one manual. Use page numbers from "
            "search_manual or from the table of contents. Tables keep their column layout. "
            "Drawings and diagrams are not included (ask the technician for a photo). Pages "
            "already read earlier in this conversation are still above: do not read them again."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "manual": {"type": "string", "description": "Manual file name, e.g. 'manual.pdf'"},
                "pages": {"type": "array", "items": {"type": "integer"},
                          "description": "Page numbers (1 = first page of the PDF), at most 6"},
            },
            "required": ["manual", "pages"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]
TOOLS.append({
    "name": "search_knowledge",
    "description": (
        "Keyword search over MAD AI's own knowledge (the client's generic engineering source): "
        "the Physical / Mechanical Problem table, the Electrical / Electronics / Circuit Problem "
        "table, the Parts table, the Other Question table, and what earlier finished cases of any "
        "lift found (causes, steps done, solved or not, technicians' real causes). Use short "
        "English keywords (part names, symptoms, fault codes). Search it as well as the manual: "
        "the client wants both sources compared. Returns up to 8 entries, best first."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "English keywords"}},
        "required": ["query"],
        "additionalProperties": False,
    },
    "strict": True,
})
TOOLS.append({
    "name": "search_internet",
    "description": (
        "Internet search on a few approved technical sites, the LAST resort. Works only when the "
        "app note says 'Internet search: allowed now'; otherwise it refuses. Give a short English "
        "query about this problem and what is still unexplained. Returns up to 4 unverified "
        "findings with their source links."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "English search request"}},
        "required": ["query"],
        "additionalProperties": False,
    },
    "strict": True,
})
MAX_TOOL_ROUNDS = 5  # look-ups per technician message before the AI must answer


@functools.lru_cache(maxsize=None)
def tools_for(module_id):
    """The tools of one module: the lift keeps TOOLS exactly; other modules get the same tools
    with their own words (fixed per module, so caching still works)."""
    if (module_id or modules.DEFAULT) == modules.DEFAULT:
        return TOOLS
    word = modules.word(module_id)
    tools = copy.deepcopy(TOOLS)
    for t in tools:
        t["description"] = (t["description"]
                            .replace("OTHER controllers", f"OTHER {word} equipment and components")
                            .replace("any lift", f"any {word}"))
    return tools

# Every diagnosis reply is this JSON (structured output): the app runs the case from it
# (stage, tree, evidence, questions). See "How the app and you work together"
# in prompts.py. All fields are required (strict JSON); empty strings and lists mean "none".
STAGES = ["confirm", "investigate", "root_cause", "repair", "verify", "recovery", "escalate",
          "answer", "emergency"]
_STR = {"type": "string"}
_ASK = {
    "type": "object",
    "properties": {"text": _STR,
                   "answer_type": {"type": "string", "enum": ["yes_no", "number", "choice", "done", "photo", "text", "verify"]},
                   "with_previous": {"type": "boolean"},
                   "options": {"type": "array", "items": _STR},
                   "unit": _STR, "min": _STR, "max": _STR,
                   "call_if": {"type": "string", "enum": ["always", "if_yes", "if_no", "if_outside"]},
                   "why": _STR, "how": _STR,
                   "cause_ids": {"type": "array", "items": _STR}},
    "required": ["text", "answer_type", "with_previous", "options", "unit", "min", "max", "call_if", "why", "how",
                 "cause_ids"],
    "additionalProperties": False,
}
# The ask is described once ("$defs") and used twice: written out twice, the AI service refuses the
# format ("compiled grammar is too large"). MOCK_AI cannot show that: after any change to this
# format, run one real case per module (scripts/run_tests.py --only tc-01 tg-01).
TURN_SCHEMA = {
    "type": "object",
    "$defs": {"ask": _ASK},
    "properties": {
        "workflow": {"type": "string", "enum": ["error_code", "physical", "electrical", "general"]},
        "stage": {"type": "string", "enum": STAGES},
        "fault_code": _STR,
        "subcode": _STR,
        "recorded": {"type": "array", "items": _STR},
        "tree_new": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": _STR, "parent": _STR, "cause": _STR,
                           "source": {"type": "string", "enum": ["this_manual", "other_manual",
                                                                  "tables", "experience", "general"]},
                           "check": _STR},
            "required": ["id", "parent", "cause", "source", "check"],
            "additionalProperties": False,
        }},
        "tree_status": {"type": "array", "items": {
            "type": "object",
            "properties": {"id": _STR,
                           "status": {"type": "string", "enum": ["open", "less_likely", "ruled_out",
                                                                  "suspected", "confirmed"]},
                           "reason": _STR},
            "required": ["id", "status", "reason"],
            "additionalProperties": False,
        }},
        "say": _STR,
        "likely": {"type": "array", "items": _STR},
        "problem_name": _STR,
        "opening": {"type": "array", "items": {"$ref": "#/$defs/ask"}},
        "opening_answered": {"type": "array", "items": {"type": "integer"}},
        "asks": {"type": "array", "items": {"$ref": "#/$defs/ask"}},
    },
    "required": ["workflow", "stage", "fault_code", "subcode", "recorded", "tree_new",
                 "tree_status", "say", "likely", "problem_name", "opening", "opening_answered", "asks"],
    "additionalProperties": False,
}


def turn_schema(module_id):
    """TURN_SCHEMA with the module's workflow names (lift: error_code, physical, electrical,
    general)."""
    if (module_id or modules.DEFAULT) == modules.DEFAULT:
        return TURN_SCHEMA
    schema = copy.deepcopy(TURN_SCHEMA)
    schema["properties"]["workflow"]["enum"] = [k for k in modules.workflow_kinds(module_id)
                                                if k != "rules"]
    # Facts about the machine for its record (G2): only for modules with numbered machines.
    keys = list(modules.field_labels(module_id)) if modules.units(module_id) else []
    if keys:
        schema["properties"]["record_updates"] = {"type": "array", "items": {
            "type": "object",
            "properties": {"field": {"type": "string", "enum": keys}, "value": _STR},
            "required": ["field", "value"], "additionalProperties": False}}
        schema["required"] = schema["required"] + ["record_updates"]
    # Facts the AI needed but could not find (G8, the spec's knowledge gaps).
    if modules.get(module_id).get("knowledge_gaps"):
        schema["properties"]["missing_info"] = {"type": "array", "items": _STR}
        schema["required"] = schema["required"] + ["missing_info"]
    # Test results PASS / FAIL / INCONCLUSIVE / NOT APPLICABLE / NOT TESTED (generator spec 14.1)
    schema["$defs"]["ask"]["properties"]["answer_type"]["enum"].append("test")
    return schema


def build_messages(case, history):
    """Turn the stored conversation (including hidden manual look-ups and the app's state
    notes, role "system") into API messages.

    The first technician message starts with a short note: equipment, site, and the manual's
    table of contents. It never changes, so prompt caching keeps every later turn cheap.
    """
    header = {
        "type": "text",
        "text": (
            f"Equipment: {case['equipment_name']}\n"
            + (f"{(modules.units(case.get('module')) or {}).get('label', 'Machine')}: {case['unit_id']}\n"
               if case.get("unit_id") else "")
            + f"Site / project: {case.get('site') or 'not given'}\n\n"
            + ("The manual(s) for this exact equipment are available through the search_manual "
               "and read_pages tools. Map of the manual(s):\n"
               if manuals.manual_map(case["equipment_id"]).startswith("Manual:") else "")
            + manuals.manual_map(case["equipment_id"])
        ),
    }
    messages = []
    for m in history:
        if m.get("local"):
            continue  # the app's own question bubbles and tap answers: shown, never sent
        content = list(m["api_content"])
        if not messages:
            content = [header] + content
        messages.append({"role": m["role"], "content": content})
    return messages


def _run_tool(case, block, handlers=None):
    """Run one tool call (manual, knowledge, or a handler the engine gives, such as the internet
    search that needs the case state). Returns a tool_result block."""
    args = block.input or {}
    try:
        if handlers and block.name in handlers:
            content = [{"type": "text", "text": handlers[block.name](args)}]
        elif block.name == "search_manual":
            scope = "other" if args.get("scope") == "other" else "this"
            hits = manuals.search_pages(manuals.case_ids(case), args.get("query", ""), scope=scope)
            if not hits:
                text = ("No pages matched. Try other English words, synonyms or the table of contents."
                        if scope == "this" else "No other controller's manual matched.")
            else:
                label = lambda f: (f"[{manuals.other_label(manuals.get_equipment(manuals.manual_owner(f)))}"
                                   "; ideas only] " if scope == "other" else "")
                text = "\n".join(f"- {label(f)}{f}, page {p}" + (f" [{s}]" if s else "") + f": {snip}"
                                 for f, p, s, snip in hits)
            content = [{"type": "text", "text": text}]
        elif block.name == "search_knowledge":
            hits = knowledge.search_knowledge(args.get("query", ""), manuals.case_ids(case))
            content = [{"type": "text", "text": "\n".join(hits) if hits else
                        "Nothing found in the knowledge tables or earlier cases for these words."}]
        elif block.name == "read_pages":
            content = manuals.page_blocks(manuals.case_ids(case), args.get("manual", ""),
                                          args.get("pages") or [])
            if not content:
                raise ValueError("no pages given")
        else:
            raise ValueError(f"unknown tool {block.name}")
        return {"type": "tool_result", "tool_use_id": block.id, "content": content}
    except ValueError as e:
        return {"type": "tool_result", "tool_use_id": block.id, "is_error": True,
                "content": [{"type": "text", "text": str(e)}]}


def _call_with_errors(fn):
    try:
        return fn()
    except anthropic.AuthenticationError:
        raise AIError(t("Anthropic API key নেই বা ভুল। .env ফাইলে ANTHROPIC_API_KEY দেখুন।",
                        "Anthropic API key is missing or wrong. Check ANTHROPIC_API_KEY in the .env file."))
    except anthropic.PermissionDeniedError:
        raise AIError(t("এই API key দিয়ে এই মডেল ব্যবহার করা যায় না।", "This API key is not allowed to use this model."))
    except anthropic.RateLimitError:
        raise AIError(t("এখন অনেক বেশি অনুরোধ। এক মিনিট পরে আবার চেষ্টা করুন।",
                        "Too many requests right now. Wait a minute and try again."))
    except anthropic.BadRequestError as e:
        msg = e.message or ""
        if "credit" in msg.lower() or "billing" in msg.lower():
            raise AIError(t("Anthropic API অ্যাকাউন্টে credit শেষ। console.anthropic.com-এ credit যোগ করুন।",
                            "The Anthropic API account has no credit left. Add credit at console.anthropic.com."))
        raise AIError(t(f"AI সার্ভিস অনুরোধটি নেয়নি: {msg}", f"The AI service rejected the request: {msg}"))
    except anthropic.APIStatusError as e:
        raise AIError(t(f"AI সার্ভিসে সমস্যা হয়েছে ({e.status_code})। একটু পরে আবার চেষ্টা করুন।",
                        f"The AI service had a problem ({e.status_code}). Try again shortly."))
    except anthropic.APIConnectionError:
        raise AIError(t("AI সার্ভিসে সংযোগ হয়নি। ইন্টারনেট সংযোগ দেখুন।",
                        "Could not reach the AI service. Check the internet connection."))


_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_PAGE_MARK = re.compile(
    r"[\[(]\s*(?:পৃষ্ঠা|পৃ\.?|pages?|p\.?)\s*([0-9০-৯]+(?:\s*[,–-]\s*[0-9০-৯]+)*)\s*[\])]",
    re.IGNORECASE)


def _pages_read(case, messages):
    """{page: manual file} for every page the AI opened with read_pages in this conversation."""
    read = {}
    for m in messages:
        if m["role"] != "assistant":
            continue
        for b in m["content"]:
            if b.get("type") == "tool_use" and b.get("name") == "read_pages":
                doc = manuals.resolve_manual(manuals.case_ids(case), (b.get("input") or {}).get("manual", ""))
                for p in (b.get("input") or {}).get("pages") or []:
                    if doc and isinstance(p, int):
                        read.setdefault(p, doc)
    return read


def _page_refs(text, read, sources):
    """Turn the AI's [পৃষ্ঠা N] marks into numbered, tappable references.

    Only pages the AI really read count; any other page mark is kept as plain text with a
    "not verified" note, so a wrong page number can never look like a checked reference.
    """
    by_page = {s["pages"]: s["n"] for s in sources}

    def pages_in(mark):
        """'197, 132' -> [197, 132]; '190-191' -> [190, 191] (short ranges only)."""
        pages = []
        for part in re.split(r"\s*,\s*", mark.translate(_BN_DIGITS)):
            a, _, b = part.partition("-") if "-" in part else part.partition("–")
            a, b = int(a), int(b or a)
            pages += list(range(a, b + 1)) if 0 <= b - a <= 5 else [a, b]
        return pages

    def repl(m):
        refs, unverified = [], []
        for page in pages_in(m.group(1)):
            if page not in read:
                unverified.append(str(page))
                continue
            key = str(page)
            if key not in by_page:
                by_page[key] = len(sources) + 1
                sources.append({"n": by_page[key], "document": read[page], "pages": key, "quote": ""})
            refs.append(f"[{by_page[key]}]")
        note = t(f" (পৃ. {', '.join(unverified)}, যাচাই হয়নি)",
                 f" (p. {', '.join(unverified)}, not verified)") if unverified else ""
        return "".join(refs) + (note if refs else note.lstrip())

    return _PAGE_MARK.sub(repl, text), sources


def _create(system, messages, last_round, module_id=modules.DEFAULT, effort=""):
    kwargs = dict(
        model=config.DIAGNOSIS_MODEL,
        max_tokens=16000,
        system=system,
        tools=tools_for(module_id),
        messages=messages,
        # Cache everything so far (default 5 minutes): the AI's look-ups for one question
        # follow each other within seconds, so each round re-reads the earlier ones cheaply.
        cache_control={"type": "ephemeral"},
        output_config={"effort": effort or config.DIAGNOSIS_EFFORT,
                       "format": {"type": "json_schema", "schema": turn_schema(module_id)}},
    )
    if last_round:
        kwargs["tool_choice"] = {"type": "none"}  # enough look-ups: answer with what you have
    # The model's hidden thinking blocks are tied to the exact instructions (system prompt and
    # tools) they were made with. When we improve the instructions, older open cases would be
    # rejected with a 400; "drop_block" makes the API drop those outdated blocks instead.
    kwargs["thinking"] = {"type": "adaptive",
                          "block_binding": {"prefix_mismatch_behavior": "drop_block"}}
    betas = ["thinking-binding-controls-2026-08-01"]
    if config.DIAGNOSIS_MODEL in _FALLBACK_MODELS:
        return _call_with_errors(lambda: client().beta.messages.create(
            betas=betas + ["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs))
    return _call_with_errors(lambda: client().beta.messages.create(betas=betas, **kwargs))


def diagnose(case, history, system, handlers=None):
    """Run one diagnosis turn, including the AI's manual look-ups.

    history: stored messages up to and including the newest technician message and the app's
    state note. system: the case's instructions (prompts.diagnosis_system).
    Returns (turn_messages, reply, model, usage). turn_messages are the new API messages, in
    order: zero or more look-up pairs (assistant tool call, user tool result), then the final
    assistant answer; all are stored and sent back unchanged on later turns. reply is the
    answer's JSON as a dict (TURN_SCHEMA).
    """
    if config.MOCK_AI:
        mock = _mock_reply if (case.get("module") or modules.DEFAULT) == modules.DEFAULT else _mock_generator_reply
        return _mock_auto(history, mock) if "Mode: Auto." in _last_note(history) else mock(history)

    messages = build_messages(case, history)
    turn = []
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "rounds": 0}
    effort = ""
    for round_no in range(1, MAX_TOOL_ROUNDS + 2):
        while True:
            response = _create(system, messages + turn, last_round=round_no > MAX_TOOL_ROUNDS,
                               module_id=case.get("module") or modules.DEFAULT, effort=effort)
            usage["rounds"] += 1
            usage["input"] += response.usage.input_tokens
            usage["output"] += response.usage.output_tokens
            usage["cache_read"] += response.usage.cache_read_input_tokens or 0
            usage["cache_write"] += response.usage.cache_creation_input_tokens or 0
            if response.stop_reason != "max_tokens" or effort:
                break
            effort = "low"  # it thought too long and was cut off: once more, with less thinking
        if response.stop_reason == "refusal":
            raise AIError(t("AI এই মেসেজের উত্তর দেয়নি। প্রশ্নটি অন্যভাবে লিখুন।",
                            "The AI declined to answer this message. Please rephrase the question."))

        # Keep the exact blocks so later turns send the conversation back unchanged.
        # by_alias: the SDK calls the fallback block's "from" field "from_" (a Python keyword
        # clash); the API only accepts "from", so save the API's own field names.
        turn.append({"role": "assistant",
                     "content": [b.model_dump(mode="json", exclude_none=True, by_alias=True)
                                 for b in response.content]})
        tool_calls = [b for b in response.content if b.type == "tool_use"]
        if not tool_calls:
            break
        results = [_run_tool(case, b, handlers) for b in tool_calls]
        if round_no == MAX_TOOL_ROUNDS:
            # The next request allows no tools. Without this note the model sometimes writes the
            # look-up it wanted as the reply.
            results.append({"type": "text", "text": "No more look-ups are possible. Answer the "
                            "technician now with what you have read, in the JSON reply."})
        turn.append({"role": "user", "content": results})
        if response.stop_reason != "tool_use":
            # Cut off (max_tokens) in the middle of a tool call. Its result is stored above so
            # the history stays valid; the check below reports the cut-off.
            break

    texts = [b.text for b in response.content if b.type == "text"]
    try:
        reply = json.loads(texts[-1])
    except (IndexError, ValueError):
        if response.stop_reason == "max_tokens":
            raise AIError(t("উত্তরটি অসম্পূর্ণ রয়ে গেছে। আবার পাঠান।", "The reply was cut off. Send it again."))
        raise AIError(t("AI-এর উত্তর পড়া যায়নি। আবার পাঠান।", "The reply could not be read. Send it again."))
    return turn, reply, response.model, usage


# Fixed reply for off-topic messages: written by the app, so it costs nothing and never varies.
# Other modules have their own in module.json ("off_topic_reply").
OFF_TOPIC_REPLY = (
    "দুঃখিত, MAD AI শুধু লিফট ও বৈদ্যুতিক কাজের সমস্যা সমাধান এবং "
    "শেখার জন্য। অনুগ্রহ করে যন্ত্রের সমস্যা, fault code, পরীক্ষা বা বৈদ্যুতিক বিষয়ে প্রশ্ন করুন।"
)



OFF_TOPIC_REPLY_EN = (
    "Sorry, MAD AI only helps with solving and learning about equipment problems and electrical "
    "work. Please ask about the machine's problem, a fault code, a test or an electrical topic."
)


def off_topic_reply(module_id, lang="bn"):
    m = modules.get(module_id)
    if lang == "en":
        return m.get("off_topic_reply_en") or OFF_TOPIC_REPLY_EN
    return m.get("off_topic_reply") or OFF_TOPIC_REPLY


_TRANSLATE_SCHEMA = {
    "type": "object",
    "properties": {"texts": {"type": "array", "items": {"type": "string"}}},
    "required": ["texts"],
    "additionalProperties": False,
}
_LANG_NAMES = {"en": "English", "bn": "Bangla (বাংলা)"}


def translate_texts(texts, lang):
    """Translate short app texts (saved opening questions) into the case's language, keeping
    technical terms, codes and units in English. Each text is translated once and kept (G3).
    On an error the original texts are used: a question in the other language is better than
    no question."""
    todo = [t for t in dict.fromkeys(texts) if t]
    done = db_translations(lang, todo)
    missing = [t for t in todo if t not in done]
    if missing and not config.MOCK_AI:
        try:
            response = _call_with_errors(lambda: client().messages.create(
                model=config.SUMMARY_MODEL, max_tokens=4000,
                system=("You translate short questions and notes of a technical assistant app for "
                        f"equipment technicians into {_LANG_NAMES.get(lang, lang)}. Simple everyday "
                        "words, short sentences. Keep technical terms, part names, fault codes, "
                        "terminal names, parameter names and units exactly as they are, in English. "
                        "Keep the meaning, the question form and the answer it expects (a Yes/No "
                        "question stays a Yes/No question). Return the texts in the same order."),
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": _TRANSLATE_SCHEMA}},
                messages=[{"role": "user", "content": json.dumps({"texts": missing}, ensure_ascii=False)}],
            ))
            out = json.loads(next(b.text for b in response.content if b.type == "text"))["texts"]
            if len(out) == len(missing):
                pairs = dict(zip(missing, out))
                save_translations(lang, pairs)
                done |= pairs
        except Exception as e:  # noqa: BLE001: a missing translation must never stop a case
            print(f"translation failed: {e}")
    return [done.get(t, t) for t in texts]


def translate_asks(asks, lang):
    """The asks with everything a person reads in the case's language (same order, same answer types)."""
    parts = [x for a in asks for x in (a["text"], a.get("why", ""), a.get("how", ""), *(a.get("options") or []))]
    texts = iter(translate_texts(parts, lang))
    return [dict(a, text=next(texts), why=next(texts), how=next(texts),
                 options=[next(texts) for _ in a.get("options") or []]) for a in asks]


def db_translations(lang, texts):
    from . import db  # here: db is imported only when a translation is needed
    return db.get_translations(lang, texts)


def save_translations(lang, pairs):
    from . import db
    db.save_translations(lang, pairs)


_TOPIC_SCHEMA = {
    "type": "object",
    "properties": {"relevant": {"type": "boolean"}, "fault_code": {"type": "string"},
                   "problem": {"type": "string"}},
    "required": ["relevant", "fault_code", "problem"],
    "additionalProperties": False,
}

# Used when the topic check is off or fails: a typed code like "E42", "e 42" or "E-42". Not a
# part of a longer name: an engine model "1104D-E44TAG" is not fault code E44.
_CODE = re.compile(r"(?<![A-Za-z0-9-])([Ee])\s*-?\s*(\d{1,3})(?![\dA-Za-z])")


def _code_in(text):
    m = _CODE.search(text or "")
    return f"E{int(m[2]):02d}" if m else ""


def check_message(last_reply, text, known_problems=None, module_id=modules.DEFAULT):
    """(relevant, fault_code, problem_id) for the technician's new message.

    relevant: about lift / electrical work (or might be). fault_code: the code the message
    mentions ("" if none). problem_id: which known problem without a code it describes, from
    known_problems {id: name} ("" if none). Both let the app load the saved tree before the
    diagnosis AI starts, so the same problem starts the same way. A tiny call (no manual, no
    history, thinking off). Any error lets the message through: a broken filter must never stop
    a technician at a lift; the diagnosis instructions also refuse off-topic questions.
    """
    known_problems = known_problems or {}
    if config.MOCK_AI or not config.TOPIC_CHECK or not text:
        return True, _code_in(text), ""  # photo-only messages go through; the AI looks at the photo
    content = ((f"Assistant's last reply:\n{last_reply[:600]}\n\n" if last_reply else "")
               + f"Technician's new message:\n{text[:2000]}")
    if known_problems:
        content += "\n\nKnown problems (id: name):\n" + "\n".join(
            f"{k}: {v}" for k, v in list(known_problems.items())[:150])
    try:
        response = _call_with_errors(lambda: client().messages.create(
            model=config.TOPIC_MODEL,
            max_tokens=256,
            system=prompts.topic_system(module_id),
            thinking={"type": "disabled"},  # a short JSON answer needs no thinking
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _TOPIC_SCHEMA}},
            messages=[{"role": "user", "content": content}],
        ))
        if response.stop_reason == "refusal":
            return False, "", ""
        raw = json.loads(next(b.text for b in response.content if b.type == "text"))
        problem = raw["problem"].strip() if raw["problem"].strip() in known_problems else ""
        return bool(raw["relevant"]), raw["fault_code"].strip() or _code_in(text), problem
    except Exception as e:  # noqa: BLE001: any failure lets the message through (see above)
        print(f"topic check failed, message allowed: {e}")
        return True, _code_in(text), ""


_MATCH_SCHEMA = {
    "type": "object",
    "properties": {"match_id": {"type": "string"}, "new_cause": {"type": "string"},
                   "check": {"type": "string"}},
    "required": ["match_id", "new_cause", "check"],
    "additionalProperties": False,
}


def match_real_cause(tree, real_cause, module_id=modules.DEFAULT):
    """Which tree cause is the technician's real cause? ({"match_id": id or "", "new_cause":
    short general English cause when none matches, "check": how to check it}). A tiny call at
    feedback time, so the tree learns causes it did not have. None in MOCK mode or on errors."""
    if config.MOCK_AI or not real_cause.strip():
        return None
    listing = "\n".join(f"{c['id']}: {c['cause']}" for c in tree)
    try:
        response = _call_with_errors(lambda: client().messages.create(
            model=config.SUMMARY_MODEL, max_tokens=1000,
            system=prompts.match_cause_system(module_id),
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _MATCH_SCHEMA}},
            messages=[{"role": "user", "content": f"Problem tree causes:\n{listing}\n\n"
                       f"Technician's real cause (often Bangla):\n{real_cause[:1000]}"}],
        ))
        if response.stop_reason == "refusal":
            return None
        return json.loads(next(b.text for b in response.content if b.type == "text"))
    except Exception as e:  # noqa: BLE001: learning must never break closing a case
        print(f"real cause match failed: {e}")
        return None


def internet_research(query, context, module_id=modules.DEFAULT):
    """A separate small call with the API's web search on the approved sites only. Separate so the
    diagnosis conversation keeps the same tools (caching, saved thinking). Returns
    (findings text, [source urls], number of searches)."""
    if config.MOCK_AI:
        return ("(TEST MODE) Finding: check the door lock contact spring tension "
                "(elevatorworld.com).\nSources: https://www.elevatorworld.com/", [], 0)
    # The basic web search: the newer one filters pages with code execution, and its own searches
    # used up the 3-search limit before the AI saw any page (tested 2026-12-13).
    approved = sites.allowed(module_id)
    if not approved:  # never a search without a list: that would be the open internet
        return "There are no approved websites: no internet search.", [], 0
    tools = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3,
              "allowed_domains": approved}]
    messages = [{"role": "user", "content": f"{context}\n\nWhat to look for: {query}"}]
    urls, searches, container = [], 0, None
    for _ in range(4):  # a long search can pause (pause_turn): send it back to continue
        kwargs = dict(model=config.SUMMARY_MODEL, max_tokens=8000, system=prompts.internet_system(module_id),
                      tools=tools, messages=messages, output_config={"effort": "low"})
        if container:
            kwargs["container"] = container
        try:
            response = _call_with_errors(lambda: client().messages.create(**kwargs))
        except AIError as e:
            # A website that closed itself to the search since it was approved: go on without it.
            closed = sites.blocked_in(str(e))
            left = [s for s in tools[0]["allowed_domains"] if s not in closed]
            if not closed or not left:
                raise
            print(f"internet search without {', '.join(closed)}: closed to the search")
            tools[0]["allowed_domains"] = left
            continue
        if getattr(response, "container", None):
            container = response.container.id
        stu = getattr(response.usage, "server_tool_use", None)
        searches += getattr(stu, "web_search_requests", 0) or 0
        for b in response.content:
            if b.type == "web_search_tool_result" and isinstance(b.content, list):
                urls += [r.url for r in b.content if getattr(r, "url", None)]
        if response.stop_reason != "pause_turn":
            break
        messages.append({"role": "assistant", "content": [
            b.model_dump(mode="json", exclude_none=True, by_alias=True) for b in response.content]})
    text = "".join(b.text for b in response.content if b.type == "text").strip()
    return text or "Nothing useful found.", list(dict.fromkeys(urls))[:8], searches


def site_blocked(site):
    """True when this website does not let the AI search it (a tiny call, without a search)."""
    if config.MOCK_AI:
        return site.startswith("blocked.")
    try:
        _call_with_errors(lambda: client().messages.create(
            model=config.SUMMARY_MODEL, max_tokens=200, output_config={"effort": "low"},
            tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 1, "allowed_domains": [site]}],
            messages=[{"role": "user", "content": "Answer only: OK"}]))
        return False
    except AIError as e:
        if sites.blocked_in(str(e)):
            return True
        raise


_ESCALATION_SCHEMA = {
    "type": "object",
    "properties": {"subject": {"type": "string"}, "body": {"type": "string"}},
    "required": ["subject", "body"],
    "additionalProperties": False,
}


def escalation_email(record, module_id=modules.DEFAULT):
    """Draft the manufacturer support email from the case record (English, facts only)."""
    if config.MOCK_AI:
        return {"subject": "Technical Support Required – (TEST MODE)",
                "body": "Dear Technical Support Team,\n\n(TEST MODE: the real AI writes this email "
                        "from the case record.)\n\n" + record[:1500] + "\n\nBest regards,\n"
                        + record.split("Signature: ", 1)[-1].split("\nController:")[0].split("\nEquipment:")[0]}
    response = _call_with_errors(lambda: client().messages.create(
        model=config.SUMMARY_MODEL, max_tokens=8000,
        system=prompts.escalation_system(module_id),
        output_config={"effort": "medium",
                       "format": {"type": "json_schema", "schema": _ESCALATION_SCHEMA}},
        messages=[{"role": "user", "content": record}],
    ))
    if response.stop_reason == "refusal":
        raise AIError(t("AI ইমেইলটি লেখেনি।", "The AI declined to write the email."))
    if response.stop_reason == "max_tokens":
        raise AIError(t("ইমেইলটি অসম্পূর্ণ রয়ে গেছে। আবার চেষ্টা করুন।", "The email was cut off. Try again."))
    return json.loads(next(b.text for b in response.content if b.type == "text"))


def summarize(case, history):
    """Short case summary in the case's language from the conversation text, using the small model."""
    lines = [f"Equipment: {case['equipment_name']}", f"Site: {case.get('site') or '-'}",
             *situation.lines(case, case.get("language")), ""]
    for m in history:
        if m.get("hidden"):
            continue  # the AI's manual look-ups; the visible answers already contain the result
        who = "Technician" if m["role"] == "user" else "MAD AI"
        photos = f" [{m['photo_count']} photo(s)]" if m.get("photo_count") else ""
        lines.append(f"{who}{photos}: {m['display_text']}")
        for c in m.get("citations") or []:
            lines.append(f"   [{c['n']}] {c['document']} page {c['pages']}")
    transcript = "\n".join(lines)
    lang = "en" if case.get("language") == "en" else "bn"

    if config.MOCK_AI:
        return t("**যন্ত্র:** ", "**Equipment:** ", lang) + case["equipment_name"] + "\n\n(MOCK summary)"

    response = _call_with_errors(lambda: client().messages.create(
        model=config.SUMMARY_MODEL,
        max_tokens=4000,
        system=prompts.summary_system(case.get("module") or modules.DEFAULT),
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": prompts.summary_instructions(lang) + transcript}],
    ))
    if response.stop_reason == "refusal":
        raise AIError(t("AI সারাংশ লেখেনি।", "The AI declined to write the summary."))
    return "".join(b.text for b in response.content if b.type == "text").strip()


_MOCK_ASK = {"unit": "", "min": "", "max": "", "why": "(TEST MODE)", "how": "", "options": [], "with_previous": False,
             "cause_ids": []}


def _mock_place(history):
    """Where a TEST MODE case is, from the last answers: "start", "checked" (a card was answered),
    "failed" (Not Solved)."""
    texts = [b.get("text", "") for m in history if m["role"] == "user" and not m.get("local")
             for b in m["api_content"] if b.get("type") == "text"]
    last = texts[-1] if texts else ""
    if len(texts) > 1 and "A new error appeared" in " ".join(texts[-2:]):
        return "start"
    if "→ Not solved" in last:
        return "failed"
    first = not any(m["role"] == "assistant" and not m.get("local") and not m.get("hidden") for m in history)
    return "start" if first else "checked"


def _last_note(history):
    """The app's newest state note (role "system") as text."""
    return next((m["api_content"][0].get("text", "") for m in reversed(history) if m["role"] == "system"), "")


def _mock_auto(history, mock):
    """TEST MODE in Auto mode: a solution at once, another one after each Not Solved. A first message
    with "?" gets a question card first."""
    note = _last_note(history)
    start, n = _mock_place(history) == "start", int(re.search(r"Solution (\d)", note)[1])
    turn, reply, model, usage = mock(history)
    said = " ".join(b.get("text", "") for m in history if m["role"] == "user" and not m.get("local")
                    for b in m["api_content"] if b.get("type") == "text")
    if start and "?" in said:
        reply = dict(reply, asks=[dict(_MOCK_ASK, text="সমস্যাটি কি সবসময় হয়?", answer_type="yes_no", call_if="always"),
                                  dict(_MOCK_ASK, text="শেষ কবে কাজ করা হয়েছে?", answer_type="text", call_if="always")])
    elif "Marked as a problem" in note:
        reply = dict(reply, stage="recovery", tree_new=[], opening=[], asks=[
            dict(_MOCK_ASK, text="ওই ধাপে কী হয়েছিল? (TEST MODE)", answer_type="text", call_if="always")])
    else:
        cid = f"c{n}"
        reply = dict(reply, stage="repair", tree_status=[{"id": cid, "status": "suspected", "reason": "TEST MODE"}],
                     say=f"(TEST MODE) সম্ভাব্য কারণ {n} (অনুমান: {['High', 'Moderate', 'Low'][n - 1]})", asks=[
            dict(_MOCK_ASK, text=f"সমাধান {n}: contact-এ ময়লা আছে কিনা দেখুন, থাকলে পরিষ্কার করুন।", answer_type="done", cause_ids=[cid],
                 how="1. Contact cleaner ও নরম কাপড় ব্যবহার করুন। (TEST MODE)"),
            dict(_MOCK_ASK, text="Lockout খুলে power চালু করুন, ১০ বার চালিয়ে দেখুন।", answer_type="verify")])
    return [{"role": "assistant", "content": [{"type": "text", "text": json.dumps(reply, ensure_ascii=False)}]}], reply, model, usage


def _mock_generator_reply(history):
    """Canned generator reply for MOCK_AI=1: an engine tree with a Yes/No, a number and a PASS /
    FAIL test, then a cause and its solution; after Not Solved one more check. TEST MODE only."""
    answers = " ".join(b.get("text", "") for m in history if m["role"] == "user" and not m.get("local")
                       for b in m["api_content"] if b.get("type") == "text")
    place = _mock_place(history)
    base = {"workflow": "engine", "fault_code": "", "subcode": "", "recorded": [], "tree_new": [],
            "tree_status": [], "say": "", "problem_name": "Engine cranks but does not start",
            "likely": [], "opening": [], "opening_answered": [], "asks": [], "record_updates": [], "missing_info": []}
    if place == "start":
        reply = dict(base, stage="confirm", recorded=["Cranks, does not start"],
                     likely=["Fuel system-এ বাতাস", "Fuel shutoff solenoid খুলছে না", "Crank speed কম"], tree_new=[
            {"id": "c1", "parent": "", "cause": "Air in the fuel system", "source": "general",
             "check": "Hand primer firm; bubbles at the bleed point"},
            {"id": "c2", "parent": "", "cause": "Fuel shutoff solenoid not opening", "source": "general",
             "check": "Solenoid click and supply during cranking"},
            {"id": "c3", "parent": "", "cause": "Cranking speed too low", "source": "general",
             "check": "Battery voltage while cranking"}], opening=[
            dict(_MOCK_ASK, text="Fuel tank-এ যথেষ্ট জ্বালানি আছে?", answer_type="yes_no",
                 call_if="if_no", cause_ids=["c1"]),
            dict(_MOCK_ASK, text="জ্বালানি কোনটি?", answer_type="choice", options=["Diesel", "Petrol", "Gas", "HFO"],
                 with_previous=True, call_if="always", cause_ids=["c1"]),
            dict(_MOCK_ASK, text="Crank করার সময় battery voltage কত?", answer_type="number", with_previous=True,
                 how="1. Meter DC 20 V range-এ দিন।\n2. Battery-র + ও − terminal-এ ধরুন।\n3. Crank করার সময় পড়ুন। (TEST MODE)",
                 unit="V", min="9.5", max="14", call_if="if_outside", cause_ids=["c3"]),
            dict(_MOCK_ASK, text="Hand primer ২০-৩০ বার চাপুন: শক্ত হয়ে গেলে PASS।", answer_type="test",
                 call_if="always", cause_ids=["c1"])])
    elif place == "failed":
        reply = dict(base, stage="recovery", tree_status=[{"id": "c1", "status": "ruled_out", "reason": "TEST MODE"}],
                     say="(TEST MODE) পরের কারণ দেখছি।",
                     asks=[dict(_MOCK_ASK, text="Start দিলে fuel solenoid-এ click শব্দ হয়?", answer_type="yes_no",
                                call_if="always", cause_ids=["c2"])])
    else:
        reply = dict(base, stage="repair", tree_status=[{"id": "c1", "status": "suspected", "reason": "TEST MODE"}],
                     say="(TEST MODE) কারণ: fuel system-এ বাতাস (অনুমান: High)",
                     asks=[dict(_MOCK_ASK, text="ইঞ্জিন বন্ধ রেখে fuel filter দেখুন: ময়লা বা পানি নেই তো?", answer_type="test",
                                how="1. Filter bowl-এর নিচে পাত্র ধরুন।\n2. Drain screw আধা প্যাঁচ খুলুন। (TEST MODE)", cause_ids=["c1"]),
                           dict(_MOCK_ASK, text="Low-pressure bleed point দিয়ে bleed করুন।", answer_type="done",
                                how="1. Bleed screw ঢিলা করুন।\n2. Hand primer চাপুন, বাতাসহীন fuel আসা পর্যন্ত।\n3. Screw টাইট করুন। (TEST MODE)",
                                cause_ids=["c1"]),
                           dict(_MOCK_ASK, text="Battery লাগিয়ে start করুন, ৫ মিনিট load ছাড়া ও ৫ মিনিট load দিয়ে চালান। "
                                "বন্ধ না হলে ঠিক আছে।", answer_type="verify")])
    turn = [{"role": "assistant", "content": [{"type": "text", "text": json.dumps(reply, ensure_ascii=False)}]}]
    return turn, reply, "mock", None


def _mock_reply(history):
    """Canned reply for MOCK_AI=1 (no cost), so every screen can be clicked through: a small tree
    with three asks of different kinds (Yes/No, number, Done); then a cause that follows the
    "same floor?" answer with its solution; after Not Solved one more check and a solution again. Marked TEST MODE: it does not
    reason like the real AI."""
    answers = " ".join(b.get("text", "") for m in history if m["role"] == "user" and not m.get("local")
                       for b in m["api_content"] if b.get("type") == "text")
    place = _mock_place(history)
    base = {"workflow": "error_code", "fault_code": "E42", "subcode": "", "recorded": [],
            "tree_new": [], "tree_status": [], "say": "", "likely": [], "problem_name": "", "opening": [],
            "opening_answered": [], "asks": []}
    if place == "start":
        reply = dict(base, stage="confirm", recorded=["E42 দেখাচ্ছে"],
                     likely=["Hall door lock contact ময়লা", "Car door lock contact বা wiring", "Supply voltage ঠিক নেই"], tree_new=[
            {"id": "c1", "parent": "", "cause": "Hall door lock contact dirty at one landing",
             "source": "this_manual", "check": "Stops near the same floor"},
            {"id": "c2", "parent": "", "cause": "Car door lock contact or wiring",
             "source": "this_manual", "check": "Stops anywhere"},
            {"id": "c3", "parent": "", "cause": "Door lock circuit supply unstable",
             "source": "general", "check": "Supply voltage"}], opening=[
            dict(_MOCK_ASK, text="সবসময় একই ফ্লোরের কাছে থামে?", answer_type="yes_no",
                 call_if="if_yes", cause_ids=["c1"]),
            dict(_MOCK_ASK, text="Encoder wiring-এর অবস্থা?", answer_type="choice", with_previous=True,
                 options=["ঠিকমতো লাগানো", "ঢিলা বা খোলা"], call_if="always", cause_ids=["c2"]),
            dict(_MOCK_ASK, text="Door lock circuit-এর supply voltage কত?", answer_type="number", with_previous=True,
                 how="1. Meter DC 200 V range-এ দিন।\n2. Door lock circuit-এর supply terminal-এ ধরুন।\n3. মানটি এখানে লিখুন। (TEST MODE)",
                 unit="V", min="100", max="120", call_if="if_outside", cause_ids=["c3"]),
            dict(_MOCK_ASK, text="Car door contact পরিষ্কার করুন (power বন্ধ ও lockout করে)। হয়েছে?",
                 answer_type="done", call_if="if_no", cause_ids=["c2"])])
    elif place == "failed":
        reply = dict(base, stage="recovery", tree_status=[{"id": "c1", "status": "ruled_out", "reason": "TEST MODE"}],
                     say="(TEST MODE) পরিষ্কার করার পরও সমস্যা আছে, তাই পরের কারণ দেখছি।",
                     asks=[dict(_MOCK_ASK, text="থামার মুহূর্তে MCB-র door lock input LED নিভে যায়?",
                                answer_type="yes_no", call_if="always", cause_ids=["c3"])])
    else:
        same_floor = "একই ফ্লোরের কাছে থামে? → হ্যাঁ" in answers
        cause, cid = (("সেই ফ্লোরের hall door lock contact ময়লা বা ঢিলা", "c1") if same_floor
                      else ("car door contact ময়লা", "c2"))
        reply = dict(base, stage="repair",
                     tree_status=[{"id": cid, "status": "suspected", "reason": "TEST MODE"}],
                     say=f"(TEST MODE) কারণ: {cause} (অনুমান: Moderate)",
                     asks=[dict(_MOCK_ASK, text="P04-29 = 1 সেট করুন।", answer_type="done", cause_ids=[cid],
                                how="1. Keypad-এ P04 group খুলুন।\n2. P04-29 বেছে 1 লিখুন ও ENTER চাপুন। (TEST MODE)"),
                           dict(_MOCK_ASK, text="Power বন্ধ অবস্থায়, inspection mode-এ door lock contact পরিষ্কার ও টাইট করুন।",
                                answer_type="done", cause_ids=[cid],
                                how="1. Contact cleaner ও নরম কাপড় ব্যবহার করুন।\n2. Screw টাইট করুন। (TEST MODE)"),
                           dict(_MOCK_ASK, text="Lockout খুলে power চালু করুন, ১০ বার চালিয়ে দেখুন। E42 না এলে ঠিক আছে।",
                                answer_type="verify")])
    turn = [{"role": "assistant", "content": [{"type": "text", "text": json.dumps(reply, ensure_ascii=False)}]}]
    return turn, reply, "mock", None
