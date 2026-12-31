"""Quality profiles and custom formats of Radarr and Sonarr: reading them, and writing the
JSON for the ones Filmarr manages.

The services keep a profile as a flat list of ``items`` from the worst quality to the best.
An item is either one quality or a group of several (a group has an ``id`` from 1000 up and a
``name``). The ``cutoff`` is the ``id`` of a quality or a group. Which qualities there are, and
what the services call them, comes from the schema each of them serves
(``/qualityprofile/schema``), not from a list in here.

``changed`` is decided by comparing what the service holds with what would be sent, after both
went through ``canonical_*``: only the fields Filmarr sets take part, and numbers that the
services write differently (``15`` and ``15.0``) are equal.
"""

from collections.abc import Mapping
from typing import Any

from filmarr.integrations.managers.base import (
    CustomFormat,
    CustomFormatDraft,
    FormatCondition,
    ProfileDraft,
    QualityOption,
)

type Json = Mapping[str, Any]

GROUP_ID_BASE = 1000
"""Groups of a profile have numbers from here on, qualities below."""
ANY_LANGUAGE = {"id": -1, "name": "Any"}
_JUNK_SOURCES = frozenset({"unknown", "workprint", "cam", "telesync", "telecine", "televisionraw"})
_JUNK_MODIFIERS = frozenset({"regional", "screener", "brdisk", "rawhd"})


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _number(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)


def _items(value: object) -> list[Json]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


# --------------------------------------------------------------------------- qualities


def option(raw: Json) -> QualityOption | None:
    """A quality of the ``quality`` key of a profile item."""
    quality_id = _number(raw.get("id"))
    name = _text(raw.get("name"))
    if quality_id is None or name is None:
        return None
    modifier = _text(raw.get("modifier"))
    return QualityOption(
        id=quality_id,
        name=name,
        source=_text(raw.get("source")),
        resolution=_number(raw.get("resolution")),
        modifier=None if modifier in (None, "none") else modifier,
    )


def schema_qualities(schema: Json) -> dict[int, Json]:
    """Every quality of the schema by its number, as the service writes it (``quality``)."""
    found: dict[int, Json] = {}
    for item in _items(schema.get("items")):
        quality = item.get("quality")
        if isinstance(quality, dict):
            if (number := _number(quality.get("id"))) is not None:
                found[number] = quality
            continue
        for member in _items(item.get("items")):
            inner = member.get("quality")
            if isinstance(inner, dict) and (number := _number(inner.get("id"))) is not None:
                found[number] = inner
    return found


def schema_options(schema: Json) -> list[QualityOption]:
    return [
        parsed
        for quality in schema_qualities(schema).values()
        if (parsed := option(quality)) is not None
    ]


# ---------------------------------------------------------------------- custom formats


def condition_wire(condition: FormatCondition) -> dict[str, Any]:
    return {
        "name": condition.name,
        "implementation": condition.kind.value,
        "negate": condition.negate,
        "required": condition.required,
        "fields": [{"name": name, "value": value} for name, value in condition.fields.items()],
    }


def format_wire(draft: CustomFormatDraft, format_id: int | None = None) -> dict[str, Any]:
    wire: dict[str, Any] = {
        "name": draft.name,
        "includeCustomFormatWhenRenaming": False,
        "specifications": [condition_wire(condition) for condition in draft.conditions],
    }
    if format_id is not None:
        wire["id"] = format_id
    return wire


def _field_values(raw: Json) -> tuple[tuple[str, float | bool | str], ...]:
    values: list[tuple[str, float | bool | str]] = []
    for item in _items(raw.get("fields")):
        name = _text(item.get("name"))
        value = item.get("value")
        if name is None:
            continue
        if isinstance(value, bool):
            values.append((name, value))
        elif isinstance(value, int | float):
            values.append((name, float(value)))
        elif isinstance(value, str):
            values.append((name, value))
    return tuple(sorted(values))


def canonical_format(wire: Json) -> tuple[Any, ...]:
    """What makes two custom formats equal for Filmarr: the conditions, in order."""
    return tuple(
        (
            _text(spec.get("implementation")),
            bool(spec.get("negate")),
            bool(spec.get("required")),
            _field_values(spec),
        )
        for spec in _items(wire.get("specifications"))
    )


def parse_format(raw: Json) -> CustomFormat | None:
    format_id = _number(raw.get("id"))
    name = _text(raw.get("name"))
    if format_id is None or name is None:
        return None
    return CustomFormat(id=format_id, name=name)


# -------------------------------------------------------------------------- profiles


def _item_wire(quality: Json, *, allowed: bool) -> dict[str, Any]:
    return {"quality": dict(quality), "items": [], "allowed": allowed}


def profile_wire(
    draft: ProfileDraft,
    schema: Json,
    formats: Mapping[str, int],
) -> dict[str, Any]:
    """The profile as the service wants it back.

    ``schema``: ``/qualityprofile/schema``. ``formats``: the number of every custom format
    that exists, by name (the service wants all of them in ``formatItems``, scored or not).

    Raises ``ValueError`` where the draft cannot be written: a quality the service does not
    have, one in two steps or both in a step and above them, a cutoff that is no step, a score
    for a format that does not exist.
    """
    qualities = schema_qualities(schema)
    used: set[int] = set()
    for step in draft.steps:
        if not step.quality_ids:
            raise ValueError(f"step {step.name!r} has no quality")
        for quality_id in step.quality_ids:
            if quality_id not in qualities:
                raise ValueError(f"the service has no quality {quality_id}")
            if quality_id in used:
                raise ValueError(f"quality {quality_id} is in two steps")
            used.add(quality_id)
    above: set[int] = set()
    for quality_id in draft.above_quality_ids:
        if quality_id not in qualities:
            raise ValueError(f"the service has no quality {quality_id}")
        if quality_id in used or quality_id in above:
            raise ValueError(f"quality {quality_id} is listed twice")
        above.add(quality_id)
    if draft.cutoff not in {step.name for step in draft.steps}:
        raise ValueError(f"the cutoff {draft.cutoff!r} is no step")
    missing = sorted(set(draft.format_scores) - set(formats))
    if missing:
        raise ValueError(f"no custom format named {', '.join(missing)}")

    # Worst first: what is not allowed and ranks below at the bottom, then the steps in the order
    # given, then what is not allowed and ranks above. The services rank a file by the place of
    # its quality in this list whether or not the quality is allowed.
    items: list[dict[str, Any]] = [
        _item_wire(quality, allowed=False)
        for quality_id, quality in qualities.items()
        if quality_id not in used and quality_id not in above
    ]
    cutoff: int | None = None
    for index, step in enumerate(draft.steps):
        if len(step.quality_ids) == 1:
            quality = qualities[step.quality_ids[0]]
            items.append(_item_wire(quality, allowed=True))
            step_id = step.quality_ids[0]
        else:
            step_id = GROUP_ID_BASE + index
            items.append(
                {
                    "id": step_id,
                    "name": step.name,
                    "items": [
                        _item_wire(qualities[quality_id], allowed=True)
                        for quality_id in step.quality_ids
                    ],
                    "allowed": True,
                }
            )
        if step.name == draft.cutoff:
            cutoff = step_id
    items.extend(
        _item_wire(qualities[quality_id], allowed=False) for quality_id in draft.above_quality_ids
    )

    wire: dict[str, Any] = {
        "name": draft.name,
        "upgradeAllowed": draft.upgrade_allowed,
        "cutoff": cutoff,
        "items": items,
        "minFormatScore": draft.min_format_score,
        "cutoffFormatScore": draft.cutoff_format_score,
        "minUpgradeFormatScore": draft.min_upgrade_format_score,
        "formatItems": [
            {"format": format_id, "name": name, "score": draft.format_scores.get(name, 0)}
            for name, format_id in sorted(formats.items(), key=lambda pair: pair[1])
        ],
    }
    if "language" in schema and draft.any_language:
        wire["language"] = dict(ANY_LANGUAGE)
    return wire


def canonical_profile(wire: Json) -> dict[str, Any]:
    """What makes two profiles equal for Filmarr: the allowed qualities in their steps, the
    qualities that are not allowed but rank above the steps, the step the cutoff points at, the
    switches and the scores that are not 0."""
    steps: list[tuple[str | None, tuple[int, ...]]] = []
    cutoff_name: str | None = None
    cutoff = _number(wire.get("cutoff"))
    items = _items(wire.get("items"))
    last_allowed = max(
        (index for index, item in enumerate(items) if item.get("allowed")), default=-1
    )
    above = sorted(
        found
        for index, item in enumerate(items)
        if index > last_allowed
        and isinstance(item.get("quality"), dict)
        and (found := _number(item["quality"].get("id"))) is not None
    )
    for item in items:
        if not item.get("allowed"):
            continue
        quality = item.get("quality")
        if isinstance(quality, dict):
            quality_id = _number(quality.get("id"))
            if quality_id is None:
                continue
            steps.append((None, (quality_id,)))
            if quality_id == cutoff:
                cutoff_name = _text(quality.get("name"))
            continue
        members = tuple(
            sorted(
                found
                for member in _items(item.get("items"))
                if isinstance(member.get("quality"), dict)
                and (found := _number(member["quality"].get("id"))) is not None
            )
        )
        steps.append((_text(item.get("name")), members))
        if _number(item.get("id")) == cutoff:
            cutoff_name = _text(item.get("name"))
    language = wire.get("language")
    return {
        "steps": steps,
        "above": tuple(above),
        "cutoff": cutoff_name,
        "upgrade": bool(wire.get("upgradeAllowed")),
        "min": _number(wire.get("minFormatScore")) or 0,
        "cutoff_score": _number(wire.get("cutoffFormatScore")) or 0,
        "min_upgrade": _number(wire.get("minUpgradeFormatScore")) or 0,
        "scores": {
            format_id: score
            for item in _items(wire.get("formatItems"))
            if (format_id := _number(item.get("format"))) is not None
            and (score := _number(item.get("score")))
        },
        "language": _number(language.get("id")) if isinstance(language, dict) else None,
    }


# ---------------------------------------------------------------------- capped copies


def _resolution(item: Json) -> int:
    quality = item.get("quality")
    return (_number(quality.get("resolution")) or 0) if isinstance(quality, dict) else 0


def _single(quality: object, *, allowed: bool) -> dict[str, Any]:
    return {"quality": quality, "items": [], "allowed": allowed}


def _usable(item: Json, max_resolution: int) -> bool:
    quality = item.get("quality")
    if not isinstance(quality, dict):
        return False
    return (
        0 < _resolution(item) <= max_resolution
        and str(quality.get("source", "")).lower() not in _JUNK_SOURCES
        and str(quality.get("modifier", "")).lower() not in _JUNK_MODIFIERS
    )


def capped_profile(profile: Json, max_resolution: int) -> dict[str, Any] | None:
    """A copy of a profile (as ``GET /qualityprofile`` gives it) that allows nothing above
    ``max_resolution``, named after it, or ``None`` where it allows nothing above anyway.

    The qualities above leave their groups and keep their place in the order, only not allowed
    any more: a file of such a quality still counts as better than anything allowed, so it is
    neither replaced nor searched an upgrade for. Order, scores and switches stay.

    Raises ``ValueError`` where nothing would be left to allow.
    """
    items = _items(profile.get("items"))
    sharp = any(
        item.get("allowed")
        and (
            _resolution(item) > max_resolution
            or any(_resolution(m) > max_resolution for m in _items(item.get("items")))
        )
        for item in items
    )
    if not sharp:
        return None
    capped: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item.get("quality"), dict):
            allowed = bool(item.get("allowed")) and _resolution(item) <= max_resolution
            capped.append(_single(item["quality"], allowed=allowed))
            continue
        members = _items(item.get("items"))
        low = [m for m in members if _resolution(m) <= max_resolution]
        high = [m for m in members if _resolution(m) > max_resolution]
        if not high:
            capped.append(dict(item))
            continue
        if len(low) > 1:
            capped.append({**item, "items": low})
        elif low:
            capped.append(_single(low[0].get("quality"), allowed=bool(item.get("allowed"))))
        capped.extend(_single(m.get("quality"), allowed=False) for m in high)

    if not any(item["allowed"] for item in capped):
        # A profile that only knew 4K: allow what is up to the maximum.
        for item in capped:
            members = _items(item.get("items"))
            if _usable(item, max_resolution) or (
                members and all(_usable(m, max_resolution) for m in members)
            ):
                item["allowed"] = True
    ids = [
        item["quality"].get("id") if isinstance(item.get("quality"), dict) else item.get("id")
        for item in capped
        if item["allowed"]
    ]
    if not ids:
        raise ValueError(f"the profile has no quality up to {max_resolution}p")

    name = str(profile.get("name") or "Profil")
    suffix = f" (max {max_resolution}p)"
    wire = {key: value for key, value in profile.items() if key != "id"}
    wire["name"] = name if name.endswith(suffix) else f"{name}{suffix}"
    wire["items"] = capped
    if wire.get("cutoff") not in ids:
        wire["cutoff"] = ids[-1]
    return wire
