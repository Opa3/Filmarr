"""The languages the rules know: the code Filmarr stores and the name Radarr and Sonarr use.

Bazarr writes the same two-letter codes. The list is short on purpose: a language that is not
here cannot be picked, and the services name many more (Filmarr looks the name up in the
service and says so when it is missing).
"""

LANGUAGES: dict[str, str] = {
    "de": "German",
    "en": "English",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "nl": "Dutch",
    "pt": "Portuguese",
    "ru": "Russian",
    "pl": "Polish",
    "tr": "Turkish",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "sv": "Swedish",
    "da": "Danish",
    "fi": "Finnish",
}
"""Code of the rules → name in Radarr and Sonarr (``/language``)."""
