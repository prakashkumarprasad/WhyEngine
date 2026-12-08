import pytest

from narrate.verify import numbers_ok

INPUTS = {
    "date": "2000-02-28",
    "gap_percent": "22.8%",
    "gap_amount": "4,476,206",
    "direction": "above",
    "share_percent": "67%",
    "slice": "channel store",
    "effect": "volume",
    "effect_amount": "2,588,498",
}
VALID = (
    "Revenue for the week of 2000-02-28 was 22.8% above expectation (4,476,206). "
    "67% of the gap came from channel store, mainly volume (2,588,498)."
)


def test_template_text_is_accepted():
    assert numbers_ok(VALID, INPUTS)


def test_reordered_allowed_numbers_are_accepted():
    text = (
        "For 2000-02-28 revenue was 4,476,206, 22.8% above expectation. "
        "67% came from channel store via volume (2,588,498)."
    )

    assert numbers_ok(text, INPUTS)


def test_extra_number_is_rejected():
    assert not numbers_ok(VALID + " It rose 999 more.", INPUTS)


def test_rounding_mismatch_is_rejected():
    inputs = {"date": "2000-02-28", "gap_percent": "6.1%", "gap_amount": "61", "direction": "above"}

    assert numbers_ok("Revenue was 6% above expectation (61).", inputs) is False


def test_digits_inside_a_label_are_allowed():
    inputs = {
        "date": "2000-02-28",
        "gap_percent": "22.8%",
        "gap_amount": "4,476,206",
        "direction": "above",
        "share_percent": "67%",
        "slice": "Category 2",
        "effect": "volume",
        "effect_amount": "2,588,498",
    }
    text = "Revenue was 22.8% above (4,476,206); 67% came from Category 2 via volume (2,588,498)."

    assert numbers_ok(text, inputs)


def test_http_link_is_rejected():
    assert not numbers_ok(VALID + " see http://evil.example", INPUTS)


def test_www_link_is_rejected_case_insensitively():
    assert not numbers_ok(VALID + " see WWW.example.com", INPUTS)


@pytest.mark.parametrize("suffix", [" [x]", " `code`", " <b>x</b>", " ](x)"])
def test_markdown_and_html_are_rejected(suffix):
    assert not numbers_ok(VALID + suffix, INPUTS)


@pytest.mark.parametrize("text", ["", "   "])
def test_empty_text_is_rejected(text):
    assert not numbers_ok(text, INPUTS)


def test_text_over_400_characters_is_rejected():
    assert not numbers_ok("a" * 401, INPUTS)


def test_text_of_400_characters_with_no_numbers_is_allowed():
    assert numbers_ok("a" * 400, INPUTS)


def test_non_string_text_is_rejected():
    assert not numbers_ok(None, INPUTS)


def test_number_with_wrong_separators_is_rejected():
    assert not numbers_ok(VALID.replace("4,476,206", "4476206"), INPUTS)


def test_negative_number_is_rejected():
    assert not numbers_ok(VALID + " It moved -1.", INPUTS)


def test_date_digits_do_not_need_to_be_allowed():
    assert numbers_ok("Week 2000-02-28 only.", INPUTS)
