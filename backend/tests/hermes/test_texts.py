"""The sentences of the tools: both languages say the same things."""

import string

from filmarr.core.hermes.texts import TEXTS, listing, say
from filmarr.core.settings.sections.hermes import HermesLanguage


def _placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_both_languages_have_the_same_keys_and_placeholders() -> None:
    german, english = TEXTS[HermesLanguage.DE], TEXTS[HermesLanguage.EN]

    assert set(german) == set(english)
    assert {key: _placeholders(text) for key, text in german.items()} == {
        key: _placeholders(text) for key, text in english.items()
    }


def test_lists_end_with_and() -> None:
    assert listing(HermesLanguage.DE, ["1"]) == "1"
    assert listing(HermesLanguage.DE, ["1", "2", "3"]) == "1, 2 und 3"
    assert listing(HermesLanguage.EN, ["1", "2"]) == "1 and 2"
    assert say(HermesLanguage.EN, "hit.requested", title="X") == "X has been requested already."
