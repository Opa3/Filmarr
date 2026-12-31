# CI

Die CI läuft ausschließlich auf GitHubs eigenen Runnern (`ubuntu-latest`). Das Repository ist
öffentlich, und ein selbst gehosteter Runner würde dann fremden Code aus Pull Requests ausführen.
Oberste Regel des Workflows: Ein Filmarr-Job fasst nur an, was er selbst angelegt hat.

## Wo die CI läuft

- **Ein Job pro Lauf.** GitHubs Runner teilen keinen Docker-Cache zwischen Jobs. Prüfung, Bau
  und Start-Test laufen nacheinander im selben Job, der zweite `docker build` nutzt den Cache
  des ersten.
- Vor dem Push lokal prüfen (`docker build --target check .`). Ein neuer Push bricht den
  laufenden Lauf desselben Branches ab.
- Ziel: Ein Lauf für einen Pull Request bleibt unter sechs Minuten.
- GitHubs Standard-Runner sind für öffentliche Repositories kostenlos. In einem privaten Fork
  zählt jeder Lauf vom Minuten-Kontingent.

Gemessen im Dezember 2026 auf `ubuntu-latest`, ohne Cache zwischen den Läufen:

| Stand | Pull Request | `main` mit Hochladen |
| --- | --- | --- |
| Gerüst (rund 40 Tests im Backend) | 1:15 min | 1:23 min |
| Fundament (360 Tests im Backend) | 1:51 min | 1:59 min |
| Oberfläche (rund 700 Tests im Backend, 146 in der Oberfläche) | 2:22 min | – |

## Wie der Workflow die Regeln einhält

| Regel | Umsetzung in `.github/workflows/ci.yml` |
| --- | --- |
| Nichts auf dem Runner installieren | Alle Prüfungen laufen innerhalb von `docker build` (Ziel `check`), auch die Prüfung der Beispiel-Compose im Image `docker:29-cli` und die der Schnipsel für das Änderungsprotokoll. Der Job selbst ruft nur `docker` auf. |
| Arbeitsverzeichnis bleibt sauber | Der Build schreibt nichts in das ausgecheckte Verzeichnis, es entstehen dort keine Dateien mit fremdem Besitzer. |
| Eindeutige Namen | Jedes Image und jeder Container heißt `filmarr-ci-<Lauf-ID>-<Versuch>`. |
| Nur Eigenes aufräumen | Ein Schritt mit `if: always()` entfernt genau diese Namen, auch nach einem Fehlschlag. Kein `prune`, kein Löschen nach Muster. |
| Keine festen Host-Ports | Der Start-Test veröffentlicht keinen Port und prüft per `docker exec` im Container. |
| Läufe stapeln sich nicht | `concurrency` pro Branch, ein neuer Lauf bricht den alten ab. |
| Zeitlimit | 20 Minuten je Job. |
| Minimale Rechte | `permissions: contents: read`, das Checkout speichert kein Token im Arbeitsverzeichnis. Nur die Jobs „… und veröffentlichen“ und „latest …“ bekommen zusätzlich `packages: write`; sie laufen nie für Pull Requests. |
| Anmeldung bei GHCR | Nur in diesen beiden Jobs, mit dem `GITHUB_TOKEN` des Laufs und einer eigenen Docker-Konfiguration unter `$RUNNER_TEMP` (`DOCKER_CONFIG`). Eine gemeinsame Docker-Anmeldung des Runners wird nie angefasst; die Konfiguration wird am Ende gelöscht. |
| Fremder Code aus Pull Requests | Läuft nur auf GitHubs Wegwerf-Runnern, mit einem Token, das nur lesen darf, und ohne Secrets. Es gibt keinen `pull_request_target`-Auslöser und keinen selbst gehosteten Runner. |
| Fremde Actions | Nur `actions/checkout`, festgenagelt auf einen Commit. |

Die Cache-Bereiche für Paketmanager heißen `filmarr-uv` und `filmarr-pnpm` und kollidieren so
beim lokalen Bauen nicht mit anderen Projekten.

## Jobs und Schritte

Ein Lauf baut in genau einem Job. Welcher es ist, hängt vom Auslöser ab:

| Job | Wann | Rechte |
| --- | --- | --- |
| Prüfen, bauen und starten | Pull Requests (auch aus Forks), Start von Hand | nur lesen |
| Prüfen, bauen, starten und veröffentlichen | Push auf `main`, Tags `v*`, nur in `Opa3/Filmarr` | zusätzlich `packages: write` |
| latest auf das höchste Release setzen | nach dem Veröffentlichen | zusätzlich `packages: write` |

Beide Jobs führen dieselben Schritte aus (im Workflow als YAML-Anker einmal beschrieben), der
zweite lädt danach das Image hoch, das den Start-Test gerade bestanden hat:

| Schritt | Inhalt |
| --- | --- |
| Runner-Voraussetzungen prüfen | Docker und buildx sind da; nennt den Runner |
| Version und Tags bestimmen | Liest die Version aus `backend/pyproject.toml`; bei einem Tag muss sie passen, sonst bricht der Lauf hier ab, bevor gebaut wird |
| Formatierung, Linting, Typprüfung und Tests | `docker build --target check .`: Backend und Oberfläche (mit dem Plugin für Tdarr) parallel, dazu Beispiel-Compose und Schnipsel |
| Image bauen | Das vollständige Image mit OCI-Labels (Quelle, Commit, Version) |
| Start- und Health-Test | `scripts/smoke-test.sh`: wird gesund, läuft nicht als root, Oberfläche wird ausgeliefert, API lehnt ohne Anmeldung ab, erster Start mit dem Code aus dem Log, Sicherung, Neustart aus der Oberfläche, Dateien in `/config` gehören `PUID:PGID`, fährt sauber herunter |
| Nach GHCR hochladen | nur im zweiten Job |
| Aufräumen | entfernt die eigenen Images, Container und Dateien |

Ausgerollt wird nie automatisch.

### Image-Tags

| Auslöser | Tags in `ghcr.io/opa3/filmarr` |
| --- | --- |
| Push auf `main` | `main`, `sha-<12 Zeichen des Commits>` |
| Tag `v1.2.3` | `1.2.3`, `1.2`, `sha-…` |
| Tag `v1.2.3-rc.1` | `1.2.3-rc.1`, `sha-…` |

Ein Versions-Tag muss zu `version` in `backend/pyproject.toml` passen.

`latest` zeigt immer auf das höchste veröffentlichte Release, nie auf den Stand von `main`
und nie auf eine Vorabversion. Dafür liest der Job „latest auf das höchste Release setzen“ nach
jedem Hochladen die Releases auf GitHub, lässt Entwürfe, Vorabversionen und alles außer `vX.Y.Z`
weg und gibt dem Image der höchsten Version zusätzlich den Namen `latest`. Gebaut wird dabei
nichts. Ein später veröffentlichtes älteres Release bewegt `latest` darum nicht zurück, ein Tag
ohne Release auf GitHub bewegt es gar nicht.
Was davon in den Compose-Eintrag gehört, steht in [betrieb.md](betrieb.md#image-und-versionen).

Das Paket ist mit dem Repository verknüpft (Label `org.opencontainers.image.source`), dadurch
darf der `GITHUB_TOKEN` es beschreiben. Seine Sichtbarkeit stellt man getrennt vom Repository in
den Einstellungen des Pakets ein: Ohne Anmeldung ziehen lässt es sich nur, wenn es öffentlich ist.

Falls Docker Hub Anfragen begrenzt, lässt sich ein Spiegel nutzen, ohne das Dockerfile zu
ändern: `docker build --build-arg BASE_REGISTRY=mirror.gcr.io/library ...`
