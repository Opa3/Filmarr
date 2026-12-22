#!/usr/bin/env python3
"""Changelog snippets: one file per pull request, merged into CHANGELOG.md at a release.

    scripts/changelog.py check                  are all snippets in changelog.d/ well-formed?
    scripts/changelog.py preview                what the next release section would contain
    scripts/changelog.py release 0.2.0          write the section, delete the snippets

Several pull requests are open at the same time. If each of them added lines to CHANGELOG.md,
they would collide on every merge. So a pull request adds `changelog.d/<short-name>.md`
instead, and nobody edits CHANGELOG.md by hand (changelog.d/README.md, CONTRIBUTING.md).

Needs nothing but Python: it also runs inside the Docker build (target `check`).
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATEGORIES = ("Neu", "Geändert", "Behoben")
"""The headings a snippet may use, in the order they appear in a release."""

UNRELEASED = "## Unveröffentlicht"
DASH = "\N{EN DASH}"
"""Stands between version and date in the heading of a release."""
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*\.md$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")
_HEADING = re.compile(r"^###\s+(.+?)\s*$")


class ChangelogError(Exception):
    """A snippet or the changelog is not as expected. The message names the file."""


@dataclass(frozen=True)
class Snippet:
    name: str
    sections: dict[str, str]
    """Category -> its list items as written, without blank lines around them."""


def parse_snippet(name: str, text: str) -> Snippet:
    if not _NAME.match(name):
        raise ChangelogError(
            f"{name}: Der Name besteht aus Kleinbuchstaben, Ziffern und Bindestrichen "
            "und endet auf .md"
        )
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for number, line in enumerate(text.splitlines(), start=1):
        heading = _HEADING.match(line)
        if heading:
            category = heading.group(1)
            if category not in CATEGORIES:
                allowed = ", ".join(CATEGORIES)
                raise ChangelogError(
                    f"{name}:{number}: Überschrift „{category}“ gibt es nicht (erlaubt: {allowed})"
                )
            if category in sections:
                raise ChangelogError(f"{name}:{number}: „{category}“ steht doppelt in der Datei")
            current = sections.setdefault(category, [])
        elif line.startswith("#"):
            raise ChangelogError(
                f"{name}:{number}: Nur Überschriften der Ebene 3 (### Neu, ### Geändert, "
                "### Behoben)"
            )
        elif current is None:
            if line.strip():
                raise ChangelogError(
                    f"{name}:{number}: Text vor der ersten Überschrift (### Neu, ### Geändert "
                    "oder ### Behoben)"
                )
        else:
            current.append(line.rstrip())
    if not sections:
        raise ChangelogError(f"{name}: Keine Überschrift (### Neu, ### Geändert oder ### Behoben)")

    cleaned: dict[str, str] = {}
    for category, lines in sections.items():
        body = "\n".join(lines).strip("\n")
        if not body.startswith("- "):
            raise ChangelogError(
                f"{name}: Unter „{category}“ steht eine Liste, jeder Eintrag beginnt mit „- “"
            )
        cleaned[category] = body
    return Snippet(name=name, sections=cleaned)


def load_snippets(directory: Path) -> list[Snippet]:
    paths = sorted(path for path in directory.glob("*.md") if path.name != "README.md")
    return [parse_snippet(path.name, path.read_text(encoding="utf-8")) for path in paths]


def merge(snippets: list[Snippet]) -> str:
    """The body of a release section: one list per category, snippets in order of their names."""
    parts: list[str] = []
    for category in CATEGORIES:
        bodies = [
            snippet.sections[category] for snippet in snippets if category in snippet.sections
        ]
        if bodies:
            parts.append(f"### {category}\n\n" + "\n".join(bodies))
    return "\n\n".join(parts)


def release(changelog: Path, directory: Path, version: str, day: date) -> list[Path]:
    """Move all snippets into a new section of the changelog. Returns the deleted files."""
    if not _VERSION.match(version):
        raise ChangelogError(f"„{version}“ ist keine Version wie 1.2.3")
    snippets = load_snippets(directory)
    if not snippets:
        raise ChangelogError(f"In {directory.name}/ liegt kein Schnipsel, es gibt nichts zu tun")
    text = changelog.read_text(encoding="utf-8")
    if re.search(rf"^## {re.escape(version)}\b", text, flags=re.MULTILINE):
        raise ChangelogError(f"{changelog.name} hat schon einen Abschnitt für {version}")
    lines = text.splitlines()
    if UNRELEASED not in lines:
        raise ChangelogError(f"{changelog.name}: Die Zeile „{UNRELEASED}“ fehlt")
    position = lines.index(UNRELEASED) + 1
    section = ["", f"## {version} {DASH} {day.isoformat()}", "", *merge(snippets).splitlines()]
    lines[position:position] = section
    changelog.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")

    removed = [directory / snippet.name for snippet in snippets]
    for path in removed:
        path.unlink()
    return removed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="check the snippets in changelog.d/")
    commands.add_parser("preview", help="print what the next release section would contain")
    cut = commands.add_parser("release", help="write the section for VERSION, delete the snippets")
    cut.add_argument("version")
    cut.add_argument("--date", type=date.fromisoformat, default=None, help="default: today")
    args = parser.parse_args(argv)

    directory = args.root / "changelog.d"
    changelog = args.root / "CHANGELOG.md"
    try:
        if args.command == "check":
            snippets = load_snippets(directory)
            if UNRELEASED not in changelog.read_text(encoding="utf-8").splitlines():
                raise ChangelogError(f"{changelog.name}: Die Zeile „{UNRELEASED}“ fehlt")
            print(f"{len(snippets)} Schnipsel in Ordnung")
        elif args.command == "preview":
            print(merge(load_snippets(directory)) or "Kein Schnipsel.")
        else:
            removed = release(changelog, directory, args.version, args.date or date.today())
            print(f"{changelog.name}: Abschnitt {args.version} aus {len(removed)} Schnipseln")
    except ChangelogError as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
