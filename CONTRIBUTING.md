# Mitarbeiten

## Sprache

- Dokumentation, Issues und Pull-Request-Texte: Deutsch.
- Code, Bezeichner und Code-Kommentare: Englisch.
- Texte der Oberfläche: immer in beiden Sprachen (`frontend/src/lib/i18n/messages/`).

## Arbeitspakete

Die Arbeitspakete sind GitHub Issues in diesem Repository. Das Unterprojekt steht als Label
(`FP-01`, `FP-02`, ...), der Meilenstein als GitHub-Meilenstein (`M0` bis `M6`). Ein Pull
Request schließt seine Issues mit `Closes #<Nummer>` in der Beschreibung.

## Branches und Pull Requests

- `main` ist immer baubar. Änderungen kommen über Pull Requests, die CI muss grün sein.
- Ein Pull Request gehört zu einem zusammenhängenden Schritt. Titel auf Deutsch.
- Gemergt wird, wenn die CI grün ist, der Branch auf dem Stand von `main` ist und keine
  Anmerkung offen ist.
- Datenbankmigrationen bilden eine einzige Kette. Die Nummer ist die nächste freie auf `main`.
  Vor dem Merge `main` hereinholen: Ist die Nummer inzwischen vergeben, die eigene Datei
  umbenennen und `down_revision` anpassen. Ein Test prüft, dass es genau ein Ende gibt.
- Die CI läuft auf GitHubs Runnern ([docs/ci.md](docs/ci.md)): vor dem Push lokal prüfen
  (`docker build --target check .`). Startet nach einem Push kein Lauf, steht der Pull Request
  meist im Konflikt mit `main`.

## Änderungsprotokoll

`CHANGELOG.md` wird nicht von Hand bearbeitet. Jeder Pull Request, der für Benutzung oder
Betrieb etwas ändert, legt einen Schnipsel `changelog.d/<kurzname>.md` an
([changelog.d/README.md](changelog.d/README.md)). Beim Release fügt
`scripts/changelog.py release <Version>` die Schnipsel zusammen.

## Gemeinsame Dateien

Filmarr ist so gebaut, dass ein neues Modul keine gemeinsame Liste ändern muss: Modelle,
API-Module, Jobs, Einstellungs-Abschnitte, Adapter und Übersetzungen werden an ihrem Ort von
selbst gefunden ([docs/entwicklung.md](docs/entwicklung.md)). Wer doch eine gemeinsame Datei
anfasst, ändert dort so wenig wie möglich.

Zwei Tests halten zusammen, was viele gleichzeitig bauen, und gehören deshalb allen:

- `backend/tests/test_architecture.py` prüft die Modulgrenzen
  ([docs/architektur.md](docs/architektur.md)). Schlägt er an, ist der Import zu ändern.
- `backend/tests/test_api_protection.py` prüft, dass jede Route unter `/api` eine Anmeldung
  verlangt. Eine Route ohne Anmeldung muss dort und in `api/security.py` eingetragen werden
  ([docs/anmeldung.md](docs/anmeldung.md#für-entwickler)).

## Commits

[Conventional Commits](https://www.conventionalcommits.org/de/), Betreff auf Englisch im
Imperativ, höchstens 72 Zeichen:

```
feat(radarr): add queue and history to the adapter
fix(jobs): keep the schedule when a run fails
```

Typen: `feat`, `fix`, `refactor`, `test`, `docs`, `ci`, `build`, `chore`. Der Bereich in
Klammern ist das Modul (`api`, `core`, `db`, `jobs`, `ui`, `docker`, der Name eines Dienstes).

## Stil

Formatierung und Linting sind automatisiert und werden von der CI erzwungen:

- Backend: `ruff format`, `ruff check`, `mypy --strict`
- Oberfläche: `prettier`, `eslint`, `svelte-check`

Vor dem Push genügt `docker build --target check .`

## Zugangsdaten

Keine Zugangsdaten, API-Keys oder Passwörter im Repository, in Issues, in Testdaten, in Logs
oder in Fehlermeldungen. Testdaten aus echten Diensten werden vorher bereinigt (keine Keys,
keine Benutzernamen, keine internen Adressen). Jeder Schlüssel, den der Code zur Laufzeit
kennt, wird mit `filmarr.logging.register_secret` angemeldet, damit er in keiner Logzeile
erscheinen kann.
