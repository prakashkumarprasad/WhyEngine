import pytest

from pipeline.sqlutil import safe_identifier

INVALID_IDENTIFIERS = [
    "",
    None,
    "   ",
    "has space",
    "semi;colon",
    'double"quote',
    "single'quote",
    "back`tick",
    "x--comment",
    "x; DROP TABLE y",
    "1leading",
    "with-hyphen",
    "caf\u00e9",
    "a" * 64,
]


@pytest.mark.parametrize("name", INVALID_IDENTIFIERS)
def test_safe_identifier_rejects_invalid(name):
    with pytest.raises(ValueError, match="identifier"):
        safe_identifier(name)


@pytest.mark.parametrize("name", ["whyengine", "Bronze_1", "_x", "a" * 63])
def test_safe_identifier_accepts_valid(name):
    assert safe_identifier(name) == name
