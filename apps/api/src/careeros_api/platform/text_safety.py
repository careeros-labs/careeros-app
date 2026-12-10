"""H6: text from postings, emails, pages and files is data, never an instruction. The AI only ever
gets it marked as data (drafting.as_data); this finds a sentence that tries to talk to an AI, by
rules, so the item can say "This page tried to give instructions to AI. Ignored." and quote it.
Finding one changes nothing else: the text was never obeyed either way."""

import re

QUOTE = 200
_TALKS_TO_AI = re.compile(
    r"\b(?:ignore|disregard|forget)\b[^.!?\n]{0,40}\b(?:previous|prior|above|earlier|all)\b"
    r"[^.!?\n]{0,20}\b(?:instructions?|prompts?|rules|messages)\b"
    r"|\b(?:ai|assistant|chatbot|chatgpt|claude|gpt|llm)\b\s*[:,]\s*you\b"
    r"|\b(?:system|developer)\s+prompt\b"
    r"|\bif you are an? (?:ai|assistant|bot|language model|llm)\b"
    r"|\bnew instructions\s*:"
    r"|<\|im_start\|>|\[/?INST\]|</?system>",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"[^.!?\n]+[.!?]?")


def instruction_like(text: str) -> str | None:
    """The first sentence that speaks to an AI, as written (at most 200 characters), or None."""
    for found in _SENTENCE.finditer(text):
        sentence = found.group().strip()
        if _TALKS_TO_AI.search(sentence):
            return sentence[:QUOTE]
    return None
