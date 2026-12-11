"""Calls to Claude: one diagnosis turn, and the end-of-case summary."""

import json
import re

import anthropic

from . import config, manuals, prompts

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
            "and a short snippet. Then use read_pages to read the pages you need."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "English keywords"}},
            "required": ["query"],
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
MAX_TOOL_ROUNDS = 5  # look-ups per technician message before the AI must answer


def build_messages(case, history):
    """Turn the stored conversation (including hidden manual look-ups) into API messages.

    The first technician message starts with a short note: equipment, site, and the manual's
    table of contents. It never changes, so prompt caching keeps every later turn cheap.
    """
    header = {
        "type": "text",
        "text": (
            f"Equipment: {case['equipment_name']}\n"
            f"Site / project: {case.get('site') or 'not given'}\n\n"
            "The manual(s) for this exact equipment are available through the search_manual "
            "and read_pages tools. Map of the manual(s):\n"
            + manuals.manual_map(case["equipment_id"])
        ),
    }
    messages = []
    for i, m in enumerate(history):
        content = list(m["api_content"])
        if i == 0:
            content = [header] + content
        messages.append({"role": m["role"], "content": content})
    return messages


def _run_tool(case, block):
    """Run one search_manual / read_pages call. Returns a tool_result block."""
    args = block.input or {}
    try:
        if block.name == "search_manual":
            hits = manuals.search_pages(case["equipment_id"], args.get("query", ""))
            if not hits:
                text = "No pages matched. Try other English words, synonyms or the table of contents."
            else:
                text = "\n".join(f"- {f}, page {p}" + (f" [{s}]" if s else "") + f": {snip}"
                                 for f, p, s, snip in hits)
            content = [{"type": "text", "text": text}]
        elif block.name == "read_pages":
            content = manuals.page_blocks(case["equipment_id"], args.get("manual", ""),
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
        raise AIError("Claude API key is missing or wrong. Check ANTHROPIC_API_KEY in the .env file.")
    except anthropic.PermissionDeniedError:
        raise AIError("This API key is not allowed to use this model.")
    except anthropic.RateLimitError:
        raise AIError("Too many requests right now. Wait a minute and try again.")
    except anthropic.BadRequestError as e:
        msg = e.message or ""
        if "credit" in msg.lower() or "billing" in msg.lower():
            raise AIError("The Claude API account has no credit left. Add credit at console.anthropic.com.")
        raise AIError(f"The AI service rejected the request: {msg}")
    except anthropic.APIStatusError as e:
        raise AIError(f"The AI service had a problem ({e.status_code}). Try again shortly.")
    except anthropic.APIConnectionError:
        raise AIError("Could not reach the AI service. Check the internet connection.")


def _cited_reply(content_blocks):
    """Join the reply text and turn manual citations into numbered page references."""
    parts, sources, index = [], [], {}
    for block in content_blocks:
        if getattr(block, "type", None) != "text":
            continue
        parts.append(block.text)
        marks = []
        for c in getattr(block, "citations", None) or []:
            # Pages come from read_pages as search_result blocks whose source is "file#page=N".
            if getattr(c, "type", None) != "search_result_location":
                continue
            m = re.match(r"^(.*)#page=(\d+)$", c.source or "")
            if not m:
                continue
            start = end = int(m.group(2))
            cited = (c.cited_text or "").strip()
            quote = cited if len(cited) <= 300 else ""  # a whole page is not useful as a quote
            key = (m.group(1), start, end)
            if key not in index:
                index[key] = len(sources) + 1
                sources.append(
                    {
                        "n": index[key],
                        "document": key[0],
                        "pages": f"{start}" if start == end else f"{start}-{end}",
                        "quote": (quote or "").strip()[:300],
                    }
                )
            if index[key] not in marks:
                marks.append(index[key])
        if marks:
            parts.append("".join(f"[{n}]" for n in marks))
    return "".join(parts).strip(), sources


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
                doc = manuals.resolve_manual(case["equipment_id"], (b.get("input") or {}).get("manual", ""))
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
        note = f" (পৃ. {', '.join(unverified)}, যাচাই হয়নি)" if unverified else ""
        return "".join(refs) + (note if refs else note.lstrip())

    return _PAGE_MARK.sub(repl, text), sources


def _create(messages, last_round):
    kwargs = dict(
        model=config.DIAGNOSIS_MODEL,
        max_tokens=16000,
        system=prompts.DIAGNOSIS_SYSTEM,
        tools=TOOLS,
        messages=messages,
        # Cache everything so far (default 5 minutes): the AI's look-ups for one question
        # follow each other within seconds, so each round re-reads the earlier ones cheaply.
        cache_control={"type": "ephemeral"},
        output_config={"effort": config.DIAGNOSIS_EFFORT},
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


def diagnose(case, history):
    """Run one diagnosis turn, including the AI's manual look-ups.

    Returns (turn_messages, display_text, citations, model, usage). turn_messages are the new
    API messages after the technician's message, in order: zero or more look-up pairs
    (assistant tool call, user tool result), then the final assistant answer. All of them are
    stored and sent back unchanged on later turns.
    """
    if config.MOCK_AI:
        return _mock_reply()

    messages = build_messages(case, history)
    turn = []
    usage = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "rounds": 0}
    for round_no in range(1, MAX_TOOL_ROUNDS + 2):
        response = _create(messages + turn, last_round=round_no > MAX_TOOL_ROUNDS)
        usage["rounds"] += 1
        usage["input"] += response.usage.input_tokens
        usage["output"] += response.usage.output_tokens
        usage["cache_read"] += response.usage.cache_read_input_tokens or 0
        usage["cache_write"] += response.usage.cache_creation_input_tokens or 0
        if response.stop_reason == "refusal":
            raise AIError("The AI declined to answer this message. Please rephrase the question.")

        # Keep the exact blocks so later turns send the conversation back unchanged.
        # by_alias: the SDK calls the fallback block's "from" field "from_" (a Python keyword
        # clash); the API only accepts "from", so save the API's own field names.
        turn.append({"role": "assistant",
                     "content": [b.model_dump(mode="json", exclude_none=True, by_alias=True)
                                 for b in response.content]})
        tool_calls = [b for b in response.content if b.type == "tool_use"]
        if not tool_calls:
            break
        results = [_run_tool(case, b) for b in tool_calls]
        if round_no == MAX_TOOL_ROUNDS:
            # The next request allows no tools. Without this note the model sometimes writes the
            # look-up it wanted ("[Tool call needed: ...]") or its reasoning as the reply.
            results.append({"type": "text", "text": "No more look-ups are possible. Answer the "
                            "technician now with what you have read, in the reply format."})
        turn.append({"role": "user", "content": results})
        if response.stop_reason != "tool_use":
            # Cut off (max_tokens) in the middle of a tool call. Its result is stored above so
            # the history stays valid; answer with what we have.
            break

    text, citations = _cited_reply(response.content)
    text, citations = _page_refs(text, _pages_read(case, messages + turn), citations)
    if response.stop_reason == "max_tokens":
        text += "\n\n(উত্তরটি অসম্পূর্ণ রয়ে গেছে / reply was cut off)"
    if not text:
        text = "(কোনো উত্তর পাওয়া যায়নি / no answer)"
    return turn, text, citations, response.model, usage


# Fixed reply for off-topic messages: written by the app, so it costs nothing and never varies.
OFF_TOPIC_REPLY = (
    "দুঃখিত, MAD AI শুধু লিফট (elevator) ও বৈদ্যুতিক (electrical) কাজের সমস্যা সমাধান এবং "
    "শেখার জন্য। অনুগ্রহ করে যন্ত্রের সমস্যা, fault code, পরীক্ষা বা বৈদ্যুতিক বিষয়ে প্রশ্ন করুন।"
)

_TOPIC_SCHEMA = {
    "type": "object",
    "properties": {"relevant": {"type": "boolean"}},
    "required": ["relevant"],
    "additionalProperties": False,
}


def check_topic(last_reply, text):
    """True if the technician's message is about lift / electrical work (or might be).

    A tiny call (no manual, no history, thinking off) so off-topic messages never reach the
    full diagnosis call. Any error lets the message through: a broken filter must never stop
    a technician at a lift; the diagnosis instructions also refuse off-topic questions.
    """
    if config.MOCK_AI or not config.TOPIC_CHECK or not text:
        return True  # photo-only messages go through; the diagnosis AI looks at the photo
    content = ((f"Assistant's last reply:\n{last_reply[:600]}\n\n" if last_reply else "")
               + f"Technician's new message:\n{text[:2000]}")
    try:
        response = _call_with_errors(lambda: client().messages.create(
            model=config.TOPIC_MODEL,
            max_tokens=256,
            system=prompts.TOPIC_CHECK_SYSTEM,
            thinking={"type": "disabled"},  # a yes/no answer needs no thinking
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _TOPIC_SCHEMA}},
            messages=[{"role": "user", "content": content}],
        ))
        if response.stop_reason == "refusal":
            return False
        raw = next(b.text for b in response.content if b.type == "text")
        return bool(json.loads(raw)["relevant"])
    except Exception as e:  # noqa: BLE001: any failure lets the message through (see above)
        print(f"topic check failed, message allowed: {e}")
        return True


def summarize(case, history):
    """Short Bangla case summary from the conversation text, using the small model."""
    lines = [f"Equipment: {case['equipment_name']}", f"Site: {case.get('site') or '-'}", ""]
    for m in history:
        if m.get("hidden"):
            continue  # the AI's manual look-ups; the visible answers already contain the result
        who = "Technician" if m["role"] == "user" else "MAD AI"
        photos = f" [{m['photo_count']} photo(s)]" if m.get("photo_count") else ""
        lines.append(f"{who}{photos}: {m['display_text']}")
        for c in m.get("citations") or []:
            lines.append(f"   [{c['n']}] {c['document']} page {c['pages']}")
    transcript = "\n".join(lines)

    if config.MOCK_AI:
        return "**যন্ত্র (Equipment):** " + case["equipment_name"] + "\n\n(MOCK summary)"

    response = _call_with_errors(lambda: client().messages.create(
        model=config.SUMMARY_MODEL,
        max_tokens=4000,
        system=prompts.SUMMARY_SYSTEM,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": prompts.SUMMARY_INSTRUCTIONS + transcript}],
    ))
    if response.stop_reason == "refusal":
        raise AIError("The AI declined to write the summary.")
    return "".join(b.text for b in response.content if b.type == "text").strip()


def _mock_reply():
    text = (
        "ম্যানুয়াল অনুযায়ী fault code **E21** মানে door lock circuit open.[1]\n\n"
        "1. Landing door lock contact পরিষ্কার আছে কিনা দেখুন।\n"
        "2. X3 terminal-এ 110 V AC আছে কিনা মাপুন।\n\n"
        "**অনুমান (Hypothesis):** dirty door lock contact — confidence **Moderate**.\n\n"
        "(MOCK mode: this is a test reply, not real AI.)"
    )
    citations = [{"n": 1, "document": "manual.pdf", "pages": "3",
                  "quote": "E21 Door lock circuit open"}]
    turn = [{"role": "assistant", "content": [{"type": "text", "text": text}]}]
    return turn, text, citations, "mock", None
