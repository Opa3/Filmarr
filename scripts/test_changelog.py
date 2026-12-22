"""Tests for scripts/changelog.py. Plain unittest, so they run without the backend's tools:

python -m unittest discover -s scripts -p 'test_*.py'
"""

import tempfile
import unittest
from datetime import date
from pathlib import Path

import changelog
from changelog import DASH, ChangelogError, load_snippets, merge, parse_snippet, release

HEADER = "# Änderungsprotokoll\n\nEinleitung.\n\n## Unveröffentlicht\n"


class ParseSnippetTest(unittest.TestCase):
    def test_sections_and_items_are_read(self) -> None:
        snippet = parse_snippet(
            "verbindungen.md",
            "### Neu\n\n- Erste Zeile,\n  die weitergeht.\n- Zweiter Eintrag.\n\n"
            "### Behoben\n\n- Ein Fehler.\n",
        )

        self.assertEqual(
            snippet.sections,
            {
                "Neu": "- Erste Zeile,\n  die weitergeht.\n- Zweiter Eintrag.",
                "Behoben": "- Ein Fehler.",
            },
        )

    def test_unknown_heading_is_refused(self) -> None:
        with self.assertRaisesRegex(ChangelogError, "x.md:1: Überschrift „Added“"):
            parse_snippet("x.md", "### Added\n\n- Something.\n")

    def test_text_before_the_first_heading_is_refused(self) -> None:
        with self.assertRaisesRegex(ChangelogError, "x.md:1: Text vor der ersten Überschrift"):
            parse_snippet("x.md", "Einfach Text.\n\n### Neu\n\n- Etwas.\n")

    def test_other_heading_levels_are_refused(self) -> None:
        with self.assertRaisesRegex(ChangelogError, "x.md:1: Nur Überschriften der Ebene 3"):
            parse_snippet("x.md", "## 0.2.0\n\n### Neu\n\n- Etwas.\n")

    def test_a_section_needs_a_list(self) -> None:
        with self.assertRaisesRegex(ChangelogError, "Unter „Neu“ steht eine Liste"):
            parse_snippet("x.md", "### Neu\n\nNur ein Satz.\n")
        with self.assertRaisesRegex(ChangelogError, "Unter „Neu“ steht eine Liste"):
            parse_snippet("x.md", "### Neu\n\n### Behoben\n\n- Etwas.\n")

    def test_an_empty_file_is_refused(self) -> None:
        with self.assertRaisesRegex(ChangelogError, "Keine Überschrift"):
            parse_snippet("x.md", "\n")

    def test_a_heading_twice_is_refused(self) -> None:
        with self.assertRaisesRegex(ChangelogError, "„Neu“ steht doppelt"):
            parse_snippet("x.md", "### Neu\n\n- A.\n\n### Neu\n\n- B.\n")

    def test_the_name_is_checked(self) -> None:
        for name in ("Verbindungen.md", "mit leerzeichen.md", "notiz.txt", "-x.md"):
            with self.subTest(name=name), self.assertRaisesRegex(ChangelogError, "Der Name"):
                parse_snippet(name, "### Neu\n\n- Etwas.\n")


class MergeTest(unittest.TestCase):
    def test_categories_come_in_a_fixed_order_and_snippets_by_name(self) -> None:
        snippets = [
            parse_snippet(
                "a-radarr.md", "### Behoben\n\n- Radarr-Fehler.\n\n### Neu\n\n- Radarr.\n"
            ),
            parse_snippet(
                "b-sonarr.md", "### Neu\n\n- Sonarr.\n\n### Geändert\n\n- Etwas anders.\n"
            ),
        ]

        self.assertEqual(
            merge(snippets),
            "### Neu\n\n- Radarr.\n- Sonarr.\n\n"
            "### Geändert\n\n- Etwas anders.\n\n"
            "### Behoben\n\n- Radarr-Fehler.",
        )

    def test_nothing_to_merge_is_empty(self) -> None:
        self.assertEqual(merge([]), "")


class ReleaseTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.directory = self.root / "changelog.d"
        self.directory.mkdir()
        (self.directory / "README.md").write_text("Regeln.\n", encoding="utf-8")
        self.changelog = self.root / "CHANGELOG.md"
        self.changelog.write_text(HEADER, encoding="utf-8")

    def write(self, name: str, text: str) -> None:
        (self.directory / name).write_text(text, encoding="utf-8")

    def test_snippets_move_into_a_new_section(self) -> None:
        self.write("jobs.md", "### Neu\n\n- Jobs.\n")
        self.write("anmeldung.md", "### Neu\n\n- Anmeldung.\n")

        removed = release(self.changelog, self.directory, "0.2.0", date(2026, 12, 20))

        self.assertEqual(
            self.changelog.read_text(encoding="utf-8"),
            HEADER + f"\n## 0.2.0 {DASH} 2026-12-20\n\n### Neu\n\n- Anmeldung.\n- Jobs.\n",
        )
        self.assertEqual(sorted(path.name for path in removed), ["anmeldung.md", "jobs.md"])
        self.assertEqual([path.name for path in self.directory.iterdir()], ["README.md"])

    def test_the_newest_release_stands_on_top(self) -> None:
        self.write("a.md", "### Neu\n\n- Erstes.\n")
        release(self.changelog, self.directory, "0.2.0", date(2026, 12, 20))
        self.write("b.md", "### Behoben\n\n- Zweites.\n")

        release(self.changelog, self.directory, "0.2.1", date(2026, 12, 21))

        text = self.changelog.read_text(encoding="utf-8")
        self.assertLess(
            text.index(f"## 0.2.1 {DASH} 2026-12-21"), text.index(f"## 0.2.0 {DASH} 2026-12-20")
        )
        self.assertLess(text.index("## Unveröffentlicht"), text.index("## 0.2.1"))

    def test_a_version_cannot_be_released_twice(self) -> None:
        self.write("a.md", "### Neu\n\n- Erstes.\n")
        release(self.changelog, self.directory, "0.2.0", date(2026, 12, 20))
        self.write("b.md", "### Neu\n\n- Zweites.\n")

        with self.assertRaisesRegex(ChangelogError, "schon einen Abschnitt für 0.2.0"):
            release(self.changelog, self.directory, "0.2.0", date(2026, 12, 21))
        self.assertTrue((self.directory / "b.md").exists())

    def test_without_snippets_nothing_is_written(self) -> None:
        with self.assertRaisesRegex(ChangelogError, "kein Schnipsel"):
            release(self.changelog, self.directory, "0.2.0", date(2026, 12, 20))
        self.assertEqual(self.changelog.read_text(encoding="utf-8"), HEADER)

    def test_a_broken_snippet_stops_the_release(self) -> None:
        self.write("a.md", "### Neu\n\n- Gut.\n")
        self.write("b.md", "### Kaputt\n\n- Schlecht.\n")

        with self.assertRaisesRegex(ChangelogError, "b.md:1"):
            release(self.changelog, self.directory, "0.2.0", date(2026, 12, 20))
        self.assertEqual(self.changelog.read_text(encoding="utf-8"), HEADER)
        self.assertEqual(len(load_snippets_names(self.directory)), 2)

    def test_the_version_is_checked(self) -> None:
        self.write("a.md", "### Neu\n\n- Erstes.\n")

        with self.assertRaisesRegex(ChangelogError, "keine Version"):
            release(self.changelog, self.directory, "v0.2", date(2026, 12, 20))


def load_snippets_names(directory: Path) -> list[str]:
    return [path.name for path in directory.glob("*.md") if path.name != "README.md"]


class CommandLineTest(unittest.TestCase):
    def test_the_snippets_of_this_repository_are_well_formed(self) -> None:
        self.assertEqual(changelog.main(["check"]), 0)

    def test_check_reports_a_broken_snippet(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "changelog.d").mkdir()
            (root / "changelog.d" / "x.md").write_text("Ohne Überschrift.\n", encoding="utf-8")
            (root / "CHANGELOG.md").write_text(HEADER, encoding="utf-8")

            self.assertEqual(changelog.main(["--root", str(root), "check"]), 1)

    def test_check_passes_and_reads_snippets(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "changelog.d").mkdir()
            (root / "changelog.d" / "x.md").write_text("### Neu\n\n- Etwas.\n", encoding="utf-8")
            (root / "CHANGELOG.md").write_text(HEADER, encoding="utf-8")

            self.assertEqual(changelog.main(["--root", str(root), "check"]), 0)
            self.assertEqual(len(load_snippets(root / "changelog.d")), 1)


if __name__ == "__main__":
    unittest.main()
