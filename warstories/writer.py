"""Optional AI writer: rewrites each chapter into livelier prose with Claude.

It is given only the chapter's own fact text, and a checker rejects any draft
that brings in a number, date or proper name the facts do not contain. Rejected
or failed drafts fall back to the hand-written text. Accepted drafts are cached
in PostGIS, so every branch is written once and then served instantly.

Turned on by setting STORY_WRITER=claude and an Anthropic credential
(ANTHROPIC_API_KEY, or a profile from `ant auth login`).
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

log = logging.getLogger(__name__)

MODEL = os.environ.get("STORY_MODEL") or "claude-opus-5-5"
PROMPT_VERSION = "v2"
SYSTEM = (
    "You rewrite one short chapter of a second-person historical story about the Second "
    "World War, set in the United Kingdom and wherever the war took the reader. Keep it in the second person, plain and factual in "
    "tone, 60 to 140 words, British spelling. Use only the facts in the chapter you are "
    "given: do not add any date, number, place, unit, person or event that is not in it, "
    "and do not drop the reader's age if it is given. Never name a real individual. Do not "
    "add a title. Reply with the chapter text only."
)

# Words the writer may use without them appearing in the facts.
ALLOWED = {"you", "your", "the", "a", "an", "it", "in", "on", "at", "by", "for", "from", "and",
           "but", "then", "now", "when", "there", "this", "that", "they", "their", "he",
           "she", "we", "british", "german", "germans", "allied", "monday", "tuesday",
           "wednesday", "thursday", "friday", "saturday", "sunday", "i", "as", "after",
           "before", "with", "of", "to", "all", "some", "most", "many", "no", "not", "one",
           "on", "so", "still", "yet", "if", "here", "what", "where", "while", "outside"}


def enabled() -> bool:
    return os.environ.get("STORY_WRITER", "").lower() == "claude"


def cache_key(chapter_id: str, text: str) -> str:
    raw = f"{PROMPT_VERSION}|{MODEL}|{chapter_id}|{text}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _tokens(text: str) -> tuple[set[str], set[str]]:
    numbers = set(re.findall(r"\d[\d,]*", text))
    numbers = {n.replace(",", "") for n in numbers}
    names = set()
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        words = re.findall(r"[A-Za-zÀ-ÿ'’-]+", sentence)
        for w in words[1:]:
            if w[0].isupper():
                names.add(w.lower().strip("'’"))
    return numbers, names


def check(facts: str, draft: str) -> list[str]:
    """Problems with a draft: numbers or names that are not in the facts."""
    fact_numbers, _ = _tokens(facts)
    fact_words = {w.lower().strip("'’") for w in re.findall(r"[A-Za-zÀ-ÿ'’-]+", facts)}
    numbers, names = _tokens(draft)
    problems = [f"number {n}" for n in sorted(numbers - fact_numbers)]
    problems += [f"name {n}" for n in sorted(names - fact_words - ALLOWED)]
    if len(draft.split()) < 20:
        problems.append("too short")
    return problems


def _client() -> Any:
    import anthropic

    return anthropic.Anthropic()


def write_one(chapter: dict[str, Any], client: Any) -> str | None:
    facts = f"Title: {chapter['title']}\nWhen: {chapter['date_label']}\nWhere: {chapter['place_name']}\n\n{chapter['text']}"
    try:
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=2000,
            system=SYSTEM,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": facts}],
        )
    except Exception as exc:  # network, auth or API errors: keep the hand-written text
        log.warning("writer failed for %s: %s", chapter["id"], exc)
        return None
    if response.stop_reason != "end_turn":
        log.warning("writer stopped for %s: %s", chapter["id"], response.stop_reason)
        return None
    draft = " ".join(b.text for b in response.content if b.type == "text").strip()
    problems = check(facts, draft)
    if problems:
        log.info("writer draft for %s rejected: %s", chapter["id"], ", ".join(problems))
        return None
    return draft


def rewrite(chapters: list[dict[str, Any]],
            cache_get: Callable[[str], str | None],
            cache_put: Callable[[str, str, str], None]) -> None:
    """Rewrite chapters in place, using and filling the cache."""
    todo = []
    for ch in chapters:
        key = cache_key(ch["id"], ch["text"])
        hit = cache_get(key)
        if hit:
            ch["facts_text"], ch["text"], ch["written_by"] = ch["text"], hit, MODEL
        else:
            todo.append((key, ch))
    if not todo:
        return
    client = _client()
    with ThreadPoolExecutor(max_workers=6) as pool:
        drafts = list(pool.map(lambda pair: write_one(pair[1], client), todo))
    for (key, ch), draft in zip(todo, drafts):
        if draft:
            cache_put(key, ch["id"], draft)
            ch["facts_text"], ch["text"], ch["written_by"] = ch["text"], draft, MODEL
