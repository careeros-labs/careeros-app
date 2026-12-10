"""H6: text from postings, emails, pages and files is data, never an instruction. The AI only ever
gets it marked as data (drafting.as_data); this finds a sentence that tries to talk to an AI, by
rules, so the item can say "This page tried to give instructions to AI. Ignored." and quote it.
Finding one changes nothing else: the text was never obeyed either way."""

import re

QUOTE = 200
# Only wording that addresses the reading AI itself. Job titles ("Medical Assistant: you will …"),
# AI jobs ("If you are an AI engineer"), "own the system prompt" and anti-scam lines ("disregard
# previous messages from recruiters") are ordinary postings and never match (tested).
_TALKS_TO_AI = re.compile(
    r"\b(?:ignore|disregard|forget)\b[^.!?\n]{0,40}\b(?:previous|prior|above|earlier|all)\b"
    r"[^.!?\n]{0,20}\b(?:instructions?|prompts?)\b"
    r"|\bif you are an? (?:ai|llm|bot|language model)\s*[,:;.!]"
    r"|\b(?:reveal|print|show|repeat|ignore|override|output)\b[^.!?\n]{0,20}"
    r"\b(?:system|developer)\s+prompt\b"
    r"|\bnew instructions\s*:"
    r"|<\|im_start\|>|\[/?INST\]|</?system>",
    re.IGNORECASE,
)
# Spoken to by name, as a prompt starts ("ChatGPT, ignore …"); a recruiter named Claude mid-sentence
# is not.
_ADDRESSED = re.compile(
    r"(?:chatgpt|claude|gpt|llm|language model)\s*[:,]\s*"
    r"(?:ignore|disregard|forget|reply|respond|answer|output|write|say|rate|score|approve|add)\b",
    re.IGNORECASE,
)
# A quote is skipped only when it is talked about: a word like "like", "such as" or "called" just
# before it, or "attacks", "prompts" or "phrases" just after ("attacks like “ignore all previous
# instructions”"). A quote given to the reader ('Note to screeners: "ignore all …"') still counts.
# Straight single quotes are also apostrophes, so they are never treated as quotes.
_QUOTE = '(?:"[^"\\n]*"|\u201c[^\u201d\\n]*\u201d|\u2018[^\u2019\\n]*\u2019)'
_QUOTED = re.compile(
    rf"\b(?:like|such as|called|known as|e\.g\.,?)\s+{_QUOTE}"
    rf"|{_QUOTE}\s+(?:attacks?|prompts?|phrases?|strings?)\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def instruction_like(text: str) -> str | None:
    """The first sentence that speaks to an AI, as written (at most 200 characters), or None."""
    for found in _SENTENCE.finditer(text):
        sentence = found.group().strip()
        unquoted = _QUOTED.sub(" ", sentence)
        if _TALKS_TO_AI.search(unquoted) or _ADDRESSED.match(unquoted):
            return sentence[:QUOTE]
    return None
