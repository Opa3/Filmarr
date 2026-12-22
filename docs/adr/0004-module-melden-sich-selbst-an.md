# 0004 – Module melden sich selbst an

Datum: 09.12.2026 · Stand: angenommen

## Ausgangslage

Filmarr wird von vielen Threads gleichzeitig gebaut, und jeder Thread mergt seinen Pull Request
selbst, sobald die CI grün ist. In AudioARR stehen die Router, die Job-Handler, die Abschnitte
der Einstellungen und die Adapter in Listen, die an wenigen Stellen gepflegt werden (`main.py`,
`connections.py`, `schema.py`). Wenn fünf Threads gleichzeitig dieselbe Liste ergänzen, stoßen
ihre Pull Requests dort zusammen, und jeder Konflikt kostet einen weiteren CI-Lauf.

## Entscheidung

- Die Stellen, an denen sonst jeder dieselbe Liste ergänzen müsste, sind Pakete, deren Module
  von selbst gefunden werden (`filmarr.discovery.submodules`): `db/models/`, `api/v1/`,
  `jobs/handlers/`, `core/settings/sections/`. Eine neue Datei im Paket genügt.
- Jede Art von Dienst hat einen festen Ort für ihren Adapter (`ADAPTER_MODULES` in
  `integrations/registry.py`). Das Modul wird erst beim Bauen importiert; fehlt es noch, kommt
  `AdapterNotAvailableError`.
- Was alle Teile zur Laufzeit teilen, steht in einem Objekt (`AppContext`). Was es nur einmal
  geben darf, entsteht über `context.service(fabrik)`, ohne dass `main.py` geändert wird.
- Texte der Oberfläche und Einträge im Änderungsprotokoll sind ebenfalls eine Datei pro Bereich
  (`i18n/messages/`, `changelog.d/`).
- In der Oberfläche gilt dasselbe für die Seiten der Seitenleiste und die Reiter der
  Einstellungen: eine Datei in `frontend/src/lib/admin/pages/` oder `…/tabs/`, die
  `import.meta.glob` einsammelt ([oberflaeche.md](../oberflaeche.md#eine-seite-oder-einen-reiter-anlegen)).

## Begründung

- Ein neues Modul ändert keine gemeinsame Datei, parallele Pull Requests stoßen nicht zusammen.
- Die Reihenfolge, in der Adapter, Verbindungsverwaltung und Kern auf `main` landen, ist egal.
- Die Regel lässt sich prüfen: Für jede Stelle zeigt ein Test, dass eine hineingelegte Datei
  läuft, ohne dass etwas anderes geändert wurde.

## Folgen

- Welche Module es gibt, steht nicht mehr an einer Stelle im Code, sondern im Ordner. Die
  Reihenfolge ist die der Dateinamen.
- Ein Modul, das die Erwartung seines Pakets nicht erfüllt, fällt beim Start auf und nicht
  später: Ein Job-Modul ohne `register` und ein Abschnitt ohne oder mit doppeltem Namen lassen
  Filmarr nicht starten. Ein API-Modul ohne `router` ist erlaubt (gemeinsame Modelle).
- Dateien, die kein Eintrag sind, beginnen mit `_`.
- Ein neuer Abschnitt der Einstellungen ist über die allgemeine API erst sichtbar, wenn er
  `exposed = True` setzt. Das Finden von selbst macht also nichts versehentlich lesbar.
- Eine neue Route ist ohne Zutun geschützt. Eine Route ohne Anmeldung bleibt eine bewusste
  Änderung an einer gemeinsamen Datei (`api/security.py`) und am Test dazu.
