import re

MAX_IDENTIFIER_LENGTH = 63

_IDENTIFIER_PATTERN = re.compile(rf"^[A-Za-z_][A-Za-z0-9_]{{0,{MAX_IDENTIFIER_LENGTH - 1}}}$")


def safe_identifier(name: str) -> str:
    """Return name if it is a safe SQL identifier, else raise ValueError."""
    if not isinstance(name, str) or not _IDENTIFIER_PATTERN.fullmatch(name):
        raise ValueError(f"invalid SQL identifier: {name!r}")
    return name
