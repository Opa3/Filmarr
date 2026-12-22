"""The reason of an intervention in one sentence, in German and English.

For the history (``message`` is German), the notifications (English built from ``data``) and
Hermes. The web UI says the same in its own words (``frontend/src/lib/i18n/messages/
problems.*.ts``), from ``kind`` and ``data``.
"""

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, Literal

from filmarr.db.models.problems import ProblemKind

type Lang = Literal["de", "en"]

_TEXTS: dict[str, dict[str, str]] = {
    "de": {
        "kind.movie": "Film",
        "kind.series": "Serie",
        "label": "„{name}“ ({kind}, {year})",
        "label.no_year": "„{name}“ ({kind})",
        "label.release": "„{name}“",
        "and": "und",
        "minutes": "{count} Min.",
        "hours": "{count} Std.",
        "days": "{count} Tagen",
        "import_blocked": "{service} importiert {label} nicht von selbst",
        "import_blocked.unmatched": "{service} weiß nicht, wohin {label} gehört",
        "download_failed": "Der Download von {label} ist fehlgeschlagen",
        "stalled.no_data": "Der Download von {label} bekommt seit {since} keine Daten",
        "stalled.no_progress": "Der Download von {label} kommt seit {since} nicht voran",
        "not_found": "Für {label} hat {service} seit {since} nichts gefunden",
        "not_found.season": (
            "Für Staffel {seasons} von {label} hat {service} seit {since} nichts gefunden"
        ),
        "not_found.seasons": (
            "Für die Staffeln {seasons} von {label} hat {service} seit {since} nichts gefunden"
        ),
        "approval": "{person} hat {label} angefragt, die Anfrage wartet auf Freigabe",
        "approval.nobody": "Die Anfrage für {label} wartet auf Freigabe",
        "request_failed": "Seerr konnte die Anfrage für {label} nicht weitergeben",
        "not_in_jellyfin": "{label} ist importiert, aber seit {since} nicht in Jellyfin",
        "not_in_jellyfin.episode": (
            "Eine Folge von {label} ist importiert, aber seit {since} nicht in Jellyfin"
        ),
        "not_in_jellyfin.episodes": (
            "{count} Folgen von {label} sind importiert, aber seit {since} nicht in Jellyfin"
        ),
        "subtitles_missing": "Für {label} fehlen seit {since} Untertitel ({languages})",
        "subtitles_missing.one": "Für einen Titel findet Bazarr keine Untertitel ({languages})",
        "subtitles_missing.many": "Für {count} Titel findet Bazarr keine Untertitel ({languages})",
        "report.video": "{person} meldet ein Problem mit dem Bild von {label}",
        "report.audio": "{person} meldet ein Problem mit dem Ton von {label}",
        "report.subtitles": "{person} meldet ein Problem mit den Untertiteln von {label}",
        "report.other": "{person} meldet ein Problem mit {label}",
        "report.nobody": "Jemand",
        "report.season": "{label}, Staffel {season}",
        "report.episode": "{label}, Staffel {season} Folge {episode}",
        "service.connection.down": "{service} ist nicht erreichbar",
        "service.connection.auth_failed": "{service} lässt Filmarr nicht herein",
        "service.health": "{service} meldet ein Problem",
        "service.disk": "In {path} ({service}) sind nur noch {free} GB frei",
        "service.indexer": "Prowlarr hat den Indexer „{indexer}“ gesperrt",
        "detail": "{sentence}: {detail}",
        "end": "{sentence}.",
        "healed": (
            "Der Download von {label} stand seit {since} still{progress}. Filmarr hat ihn "
            "entfernt und das Release gesperrt, {service} sucht ein anderes{tries}"
        ),
        "healed.progress": " ({percent} % geladen)",
        "healed.tries": " (Versuch {tries} von {most})",
    },
    "en": {
        "kind.movie": "film",
        "kind.series": "series",
        "label": "“{name}” ({kind}, {year})",
        "label.no_year": "“{name}” ({kind})",
        "label.release": "“{name}”",
        "and": "and",
        "minutes": "{count} min",
        "hours": "{count} h",
        "days": "{count} days",
        "import_blocked": "{service} does not import {label} by itself",
        "import_blocked.unmatched": "{service} cannot tell where {label} belongs",
        "download_failed": "The download of {label} failed",
        "stalled.no_data": "The download of {label} has got no data for {since}",
        "stalled.no_progress": "The download of {label} has made no progress for {since}",
        "not_found": "{service} has found nothing for {label} in {since}",
        "not_found.season": (
            "{service} has found nothing for season {seasons} of {label} in {since}"
        ),
        "not_found.seasons": (
            "{service} has found nothing for seasons {seasons} of {label} in {since}"
        ),
        "approval": "{person} requested {label}, the request waits for approval",
        "approval.nobody": "The request for {label} waits for approval",
        "request_failed": "Seerr could not hand on the request for {label}",
        "not_in_jellyfin": "{label} is imported, but not in Jellyfin for {since}",
        "not_in_jellyfin.episode": (
            "One episode of {label} is imported, but not in Jellyfin for {since}"
        ),
        "not_in_jellyfin.episodes": (
            "{count} episodes of {label} are imported, but not in Jellyfin for {since}"
        ),
        "subtitles_missing": "Subtitles for {label} have been missing for {since} ({languages})",
        "subtitles_missing.one": "Bazarr finds no subtitles for one title ({languages})",
        "subtitles_missing.many": "Bazarr finds no subtitles for {count} titles ({languages})",
        "report.video": "{person} reports a problem with the picture of {label}",
        "report.audio": "{person} reports a problem with the sound of {label}",
        "report.subtitles": "{person} reports a problem with the subtitles of {label}",
        "report.other": "{person} reports a problem with {label}",
        "report.nobody": "Somebody",
        "report.season": "{label}, season {season}",
        "report.episode": "{label}, season {season} episode {episode}",
        "service.connection.down": "{service} is not reachable",
        "service.connection.auth_failed": "{service} does not let Filmarr in",
        "service.health": "{service} reports a problem",
        "service.disk": "Only {free} GB are free in {path} ({service})",
        "service.indexer": "Prowlarr blocked the indexer “{indexer}”",
        "detail": "{sentence}: {detail}",
        "end": "{sentence}.",
        "healed": (
            "The download of {label} had stood still for {since}{progress}. Filmarr removed it "
            "and blocked the release, {service} searches for another{tries}"
        ),
        "healed.progress": " ({percent} % loaded)",
        "healed.tries": " (attempt {tries} of {most})",
    },
}

DETAIL_LENGTH = 200
"""The service's own words are cut to this in a sentence."""

SERVICES = {
    "radarr": "Radarr",
    "sonarr": "Sonarr",
    "seerr": "Seerr",
    "jellyfin": "Jellyfin",
    "bazarr": "Bazarr",
    "sabnzbd": "SABnzbd",
    "qbittorrent": "qBittorrent",
    "prowlarr": "Prowlarr",
}


def _say(language: Lang, key: str, **params: Any) -> str:
    return _TEXTS[language][key].format(**params)


def label(language: Lang, name: str, kind: str | None, year: int | None) -> str:
    """``„Dune“ (Film, 2021)``; a release without a title only in quotes."""
    if kind not in ("movie", "series"):
        return _say(language, "label.release", name=name)
    kind_word = _say(language, f"kind.{kind}")
    if year is None:
        return _say(language, "label.no_year", name=name, kind=kind_word)
    return _say(language, "label", name=name, kind=kind_word, year=year)


def duration(language: Lang, span: timedelta) -> str:
    """``12 Min.``, ``3 Std.``, ``2 Tagen``: rounded up, at least a minute."""
    minutes = max(1, -(-int(span.total_seconds()) // 60))
    if minutes < 60:
        return _say(language, "minutes", count=minutes)
    hours = round(minutes / 60)
    if hours < 48:
        return _say(language, "hours", count=hours)
    return _say(language, "days", count=round(hours / 24))


def listing(language: Lang, items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} {_say(language, 'and')} {items[-1]}"


def cut(text: str, length: int = DETAIL_LENGTH) -> str:
    text = " ".join(text.split())
    return text if len(text) <= length else f"{text[: length - 1].rstrip()}…"


def reason(
    language: Lang,
    kind: ProblemKind,
    data: Mapping[str, Any],
    *,
    name: str | None,
    year: int | None = None,
    detail: str | None = None,
    since: datetime | None = None,
    now: datetime | None = None,
) -> str:
    """Why the intervention waits, as one sentence with a full stop (or the question mark the
    service's own words end with).

    ``name`` and ``year`` are the title's; without a title the release (or nothing) is named.
    ``detail`` (the service's words) is added after a colon where it says more.
    """
    title_kind = data.get("title_kind")
    # ``media_name``: a title Filmarr does not know, named by Seerr (reports).
    shown = name or data.get("release") or data.get("media_name") or "?"
    the_label = label(language, str(shown), title_kind if name else None, year if name else None)
    service = SERVICES.get(str(data.get("service")), str(data.get("service") or ""))
    span = duration(language, (now - since) if since and now else timedelta())
    add_detail = True
    match kind:
        case ProblemKind.IMPORT_BLOCKED:
            key = "import_blocked" if name else "import_blocked.unmatched"
            sentence = _say(language, key, service=service, label=the_label)
        case ProblemKind.DOWNLOAD_FAILED:
            sentence = _say(language, "download_failed", label=the_label)
        case ProblemKind.STALLED:
            key = "stalled.no_data" if data.get("reason") == "no_data" else "stalled.no_progress"
            sentence = _say(language, key, label=the_label, since=span)
            add_detail = False
        case ProblemKind.NOT_FOUND:
            seasons = [str(number) for number in data.get("seasons") or []]
            key = "not_found"
            if data.get("partial") and seasons:  # the series has other seasons already
                key += ".season" if len(seasons) == 1 else ".seasons"
            sentence = _say(
                language,
                key,
                label=the_label,
                service=service,
                since=span,
                seasons=listing(language, seasons),
            )
        case ProblemKind.APPROVAL:
            person = data.get("requested_by")
            sentence = (
                _say(language, "approval", person=person, label=the_label)
                if person
                else _say(language, "approval.nobody", label=the_label)
            )
            add_detail = False
        case ProblemKind.REQUEST_FAILED:
            sentence = _say(language, "request_failed", label=the_label)
        case ProblemKind.NOT_IN_JELLYFIN:
            missing = data.get("missing")
            key = "not_in_jellyfin"
            if isinstance(missing, int):  # episodes of a series Jellyfin shows in part
                key += ".episode" if missing == 1 else ".episodes"
            sentence = _say(language, key, label=the_label, since=span, count=missing)
            add_detail = False
        case ProblemKind.SUBTITLES_MISSING:
            languages = [str(code) for code in data.get("languages") or []]
            count = data.get("count")
            key = "subtitles_missing"
            if isinstance(count, int):  # all titles in one (before 0.6.0: one per title)
                key += ".one" if count == 1 else ".many"
            sentence = _say(
                language,
                key,
                count=count,
                label=the_label,
                since=span,
                languages=", ".join(languages) or "?",
            )
            add_detail = False
        case ProblemKind.REPORT:
            sentence = _report_sentence(language, data, the_label)
        case ProblemKind.SERVICE:
            sentence = _service_sentence(language, data, service)
    if add_detail and detail:
        sentence = _say(language, "detail", sentence=sentence, detail=cut(detail))
    sentence = sentence.rstrip(".")
    if sentence.endswith(("!", "?", "…")):
        return sentence  # the service's own words end it already
    return _say(language, "end", sentence=sentence)


def healed(
    language: Lang,
    data: Mapping[str, Any],
    *,
    name: str | None,
    year: int | None = None,
    span: timedelta,
) -> str:
    """What Filmarr did about a stuck download by itself (``core/problems/heal.py``), as one
    sentence with a full stop. ``data`` is that of the event ``problem.healed``."""
    shown = name or data.get("release") or "?"
    the_label = label(
        language, str(shown), data.get("kind") if name else None, year if name else None
    )
    service = SERVICES.get(str(data.get("service")), str(data.get("service") or ""))
    percent = data.get("progress")
    progress = (
        _say(language, "healed.progress", percent=percent)
        if isinstance(percent, int) and not isinstance(percent, bool)
        else ""
    )
    tries, most = data.get("tries"), data.get("max_tries")
    attempt = (
        _say(language, "healed.tries", tries=tries, most=most)
        if isinstance(tries, int) and isinstance(most, int)
        else ""
    )
    sentence = _say(
        language,
        "healed",
        label=the_label,
        since=duration(language, span),
        progress=progress,
        service=service,
        tries=attempt,
    )
    return _say(language, "end", sentence=sentence)


def _report_sentence(language: Lang, data: Mapping[str, Any], the_label: str) -> str:
    season, episode = data.get("season"), data.get("episode")
    if season is not None and episode is not None:
        the_label = _say(
            language, "report.episode", label=the_label, season=season, episode=episode
        )
    elif season is not None:
        the_label = _say(language, "report.season", label=the_label, season=season)
    kind = str(data.get("issue_type") or "other")
    key = f"report.{kind}" if f"report.{kind}" in _TEXTS[language] else "report.other"
    person = data.get("reporter") or _say(language, "report.nobody")
    return _say(language, key, person=person, label=the_label)


def _service_sentence(language: Lang, data: Mapping[str, Any], service: str) -> str:
    name = str(data.get("name") or service)
    match data.get("subject"):
        case "connection":
            state = "auth_failed" if data.get("state") == "auth_failed" else "down"
            return _say(language, f"service.connection.{state}", service=name)
        case "disk":
            free = round(int(data.get("free_bytes") or 0) / 1024**3)
            return _say(language, "service.disk", path=data.get("path"), service=name, free=free)
        case "indexer":
            return _say(language, "service.indexer", indexer=data.get("indexer"))
        case _:
            return _say(language, "service.health", service=name)
