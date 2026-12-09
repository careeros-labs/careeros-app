"""Text cells that Excel shows as text and never runs, for every file we export."""

# Excel runs a cell that starts with one of these as a formula, even in a CSV file.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n")


def safe_cell(value: str | None) -> str:
    text = value or ""
    return "'" + text if text.startswith(_FORMULA_START) else text
