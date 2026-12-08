import re

MAX_TEXT_LENGTH = 400
BANNED_SUBSTRINGS = ("http", "www", "[", "]", "`", "<", ">")
NUMBER_PATTERN = re.compile(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|[-+]?\d+(?:\.\d+)?%?")
DIGIT_PATTERN = re.compile(r"\d+")
NUMERIC_INPUT_KEYS = ("gap_percent", "gap_amount", "share_percent", "effect_amount")


def numbers_ok(text, inputs) -> bool:
    """Return True when text is short, safe and uses only allowed numbers."""
    if not isinstance(text, str):
        return False
    stripped = text.strip()
    if not stripped or len(stripped) > MAX_TEXT_LENGTH:
        return False
    if any(banned in stripped.lower() for banned in BANNED_SUBSTRINGS):
        return False
    date = inputs.get("date")
    without_date = stripped.replace(date, "") if isinstance(date, str) else stripped
    allowed = _allowed_tokens(inputs)
    return all(token in allowed for token in NUMBER_PATTERN.findall(without_date))


def _allowed_tokens(inputs) -> set[str]:
    allowed = set()
    for key in NUMERIC_INPUT_KEYS:
        value = inputs.get(key)
        if isinstance(value, str) and value:
            allowed.add(value)
    label = inputs.get("slice")
    if isinstance(label, str):
        allowed.update(DIGIT_PATTERN.findall(label))
    return allowed
