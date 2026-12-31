# Filmarr

Selbst gehostete Leitstelle für Filme und Serien. Filmarr sitzt zwischen dem Chat-Agenten Hermes
und den Diensten, die die Arbeit machen: Seerr (Wünsche), Radarr und Sonarr (Verwaltung),
Prowlarr (Indexer), SABnzbd und qBittorrent (Downloads), Bazarr (Untertitel) und Jellyfin
(Wiedergabe). Filmarr ersetzt keinen davon. Es verfolgt einen Titel vom Wunsch in Seerr bis zur
Wiedergabe in Jellyfin, zeigt, wo etwas hängt, und gibt Hermes Werkzeuge und Rückmeldungen.
Gewünscht wird weiter in Seerr, ein eigenes Wunsch-Portal hat Filmarr nicht.

Filmarr ist die Schwester von AudioARR (Hörbücher): gleicher Stack, gleicher Aufbau, gleiches
Aussehen ([Entscheidung 0002](docs/adr/0002-verhaeltnis-zu-audioarr.md)).

**Anleitung:** Wer Filmarr einrichten und benutzen will, fängt mit
[docs/anleitung.md](docs/anleitung.md) an: Einrichten Schritt für Schritt, alle Seiten, Hermes
im Chat, Pflege.

**Stand:** Release 0.11.0 (31.12.2026), alles aus dem Plan außer den optionalen Paketen:
Verbindungen zu allen acht Diensten, Abgleich und Spur jedes Titels, Übersicht, Filme & Serien,
Anfragen, Aktivität, Kalender, Untertitel, Wiedergaben mit „Nicht mehr angeschaut“, Aufräumen,
Eingriffe (auch über Hermes), Statistik, Systemseite, Benachrichtigungen mit Wochenübersicht,
Personen und Leser, Einrichtungs-Assistent und Rundgang. Seit 0.3.0 dazu, alles zunächst aus:
Verbindung zu AudioARR mit gemeinsamer Gesamtübersicht, Buchvorlagen zu Filmen und Serien,
hängende Downloads ersetzen sich selbst, Qualitätsregeln und der gemeinsame Hermes-Skill
`medien`; seit 0.4.0 die KI-Hilfen (Anbieter, Rat bei Eingriffen, Vorschläge); neu in 0.5.0 Eingriffe
gesammelt erledigen, „Einrichtung prüfen“, Suche in den Einstellungen, Einstellungen von AudioARR
übernehmen, Farbthemen, Update-Hinweis und Vorschläge mit Hörbüchern; neu in 0.6.0 Problemmeldungen
aus Seerr, Fortschritt beim Jellyfin-Scan und Aufräumen auch für Titel, die nur in Jellyfin liegen;
0.7.0 macht vor allem Anmeldung, API-Key und Hermes sicherer; neu in 0.8.0 „Löschen und neu suchen“
und die Sperrliste; mit 0.8.1 reicht `medien` auch E-Book-Wünsche an AudioARR weiter; 0.9.0 verkleinert
große Dateien mit Tdarr; mit 0.10.0 kam die Statistik dazu sowie zu Personen und Technik; neu in 0.11.0
verkleinert es mit mehr Qualität und auf Wunsch auch große 1080p-Dateien. Was sich je Version ändert,
steht in [CHANGELOG.md](CHANGELOG.md).

Hier liegen Code, CI und die technische Dokumentation unter [`docs/`](docs/).

## Aufbau

| Pfad                 | Inhalt                                                       |
| -------------------- | ------------------------------------------------------------ |
| `backend/`           | Python 3.13, FastAPI, SQLAlchemy mit SQLite, Alembic         |
| `frontend/`          | Svelte 5 mit SvelteKit, als statische Single-Page-App gebaut |
| `Dockerfile`         | Ein Image mit Backend und Oberfläche                         |
| `docker/`            | Startskript und Beispiel-Compose                             |
| `scripts/`           | Hilfsskripte, die auch die CI benutzt                        |
| `changelog.d/`       | Ein Schnipsel pro Pull Request für das Änderungsprotokoll    |
| `.github/workflows/` | CI                                                           |
| `docs/`              | Architektur, Entscheidungen, CI-Regeln, Betrieb              |

## Entwickeln

Voraussetzungen: [uv](https://docs.astral.sh/uv/), Node.js 22 mit pnpm (über `corepack enable`),
für das Image Docker.

```sh
# Backend auf http://localhost:8586
cd backend
uv sync
FILMARR_CONFIG_DIR=../config uv run filmarr

# Oberfläche mit Live-Reload auf http://localhost:5173 (leitet /api an das Backend weiter)
cd frontend
pnpm install
pnpm dev
```

Wo ein neues Modul hingehört, steht in [docs/entwicklung.md](docs/entwicklung.md).

## Prüfen

Ein Befehl prüft alles genau so wie die CI (Formatierung, Linting, Typen, Tests für Backend und
Oberfläche, Beispiel-Compose, Schnipsel für das Änderungsprotokoll):

```sh
docker build --target check .
```

Einzeln und schneller während der Arbeit:

```sh
cd backend && uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest
cd frontend && pnpm format && pnpm lint && pnpm check && pnpm test
```

## Image bauen und starten

```sh
docker build -t filmarr:dev .
scripts/smoke-test.sh filmarr:dev          # startet, prüft und entfernt den Container wieder
docker run --rm -p 8586:8586 -v filmarr-config:/config filmarr:dev
```

| Variable              | Standard    | Bedeutung                                                      |
| --------------------- | ----------- | -------------------------------------------------------------- |
| `PUID`, `PGID`        | `1000`      | Benutzer und Gruppe, unter denen die Anwendung läuft           |
| `UMASK`               | `022`       | Rechte neu angelegter Dateien                                  |
| `TZ`                  | –           | Zeitzone, zum Beispiel `Europe/Berlin`                         |
| `FILMARR_PORT`        | `8586`      | Port der Weboberfläche und API                                 |
| `FILMARR_LOG_LEVEL`   | `INFO`      | `DEBUG`, `INFO`, `WARNING` oder `ERROR`                        |
| `FILMARR_LOG_FORMAT`  | `text`      | `text` oder `json`                                             |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Adresse des Reverse-Proxys, dem Filmarr `X-Forwarded-*` glaubt |

`/config` ist der einzige Ordner, den Filmarr braucht: Dort liegen die Datenbank, der Schlüssel
für die Zugangsdaten und die Sicherungen. Medienordner bekommt Filmarr nicht, es fasst keine
Mediendateien an. Verbindungen und Zugangsdaten der Dienste werden in der Oberfläche
eingetragen und verschlüsselt gespeichert, nicht über Umgebungsvariablen.

Beim ersten Start steht im Log ein Einrichtungscode (`docker logs … | grep "setup code"`), mit
dem man den Admin-Zugang anlegt. Hinter einem Reverse-Proxy braucht Filmarr
`FORWARDED_ALLOW_IPS`. Beides steht in [docs/anmeldung.md](docs/anmeldung.md).

Zum Betreiben: [docs/installation.md](docs/installation.md) mit der Beispiel-Compose
[`docker/compose.example.yaml`](docker/compose.example.yaml), auf YAMS
[docs/betrieb.md](docs/betrieb.md).

## Weiterlesen

- [Anleitung: einrichten und benutzen](docs/anleitung.md)
- [Architektur und Modulgrenzen](docs/architektur.md)
- [Entwickeln: wo ein neues Modul hingehört](docs/entwicklung.md)
- [Oberfläche: Rahmen, neue Seiten, Bausteine, Einstellungen](docs/oberflaeche.md)
- [Anmeldung: erster Start, Keycloak, wer Admin ist, API-Key](docs/anmeldung.md)
- [Einstellungen und Zugangsdaten](docs/einstellungen.md)
- [Job-Queue und Zeitplaner](docs/jobs.md)
- [Verbindungen zu den Diensten, Überwachung, Webhooks](docs/verbindungen.md)
- [AudioARR: die Schwester-App für Hörbücher verbinden](docs/audioarr.md)
- [Gesamtübersicht: Filmarr und AudioARR auf einer Seite](docs/gesamtuebersicht.md)
- [Einstellungen von AudioARR übernehmen: KI, Benachrichtigungen und Download-Dienste nur einmal eintragen](docs/einstellungen-teilen.md)
- [Update-Hinweis: Filmarr sagt, wenn eine neue Version da ist](docs/updates.md)
- [Vorschläge aus beiden Welten: Filme und Hörbücher zusammen in die KI-Vorschläge](docs/vorschlaege-gemeinsam.md)
- [Benachrichtigungen: Kanäle, Regeln, Web-Push](docs/benachrichtigungen.md)
- [Datenmodell: Titel, Stand in einem Wort, Spur](docs/datenmodell.md)
- [Abgleich mit den Diensten, API und Demo-Welt](docs/abgleich.md)
- [Überblick-Seiten und Live-Aktualisierung](docs/ueberblick.md)
- [Hermes: MCP-Server, Werkzeuge, Rückmeldungen](docs/hermes.md)
- [Eingriffe: erkennen, entscheiden, löschen mit Nachfrage](docs/eingriffe.md)
- [Kalender](docs/kalender.md), [Untertitel](docs/untertitel.md),
  [Wiedergaben und „Nicht mehr angeschaut“](docs/wiedergaben.md),
  [Aufräumen: Vorschläge, übergehen, mit Nachfrage löschen](docs/aufraeumen.md),
  [Buchvorlagen: auf welchem Buch ein Film beruht](docs/buchvorlagen.md),
  [Statistik](docs/statistik.md)
- [Qualitätsregeln: Auflösung, Größe, Sprachen als Profil in Radarr, Sonarr und Bazarr](docs/qualitaet.md)
- [Verkleinern: große Dateien mit Tdarr auf 1080p rechnen und Platz sparen](docs/verkleinern.md)
- [KI-Hilfen: Anbieter, Ersatz bei Fehlern, Grenzen, Protokoll](docs/ki.md)
- [Einführung: Einrichtungs-Assistent und Rundgang](docs/einfuehrung.md)
- Die Dienste im Einzelnen: [Radarr und Sonarr](docs/radarr-sonarr.md),
  [Seerr](docs/seerr.md), [Jellyfin](docs/jellyfin.md), [Bazarr](docs/bazarr.md),
  [SABnzbd und qBittorrent](docs/download-clients.md), [Prowlarr](docs/prowlarr.md)
- [Betrieb: Image, Versionen, Compose-Eintrag, Sicherung, Wiederherstellung](docs/betrieb.md)
- [Installation: Beispiel-Compose und Einrichten auf YAMS](docs/installation.md)
- [Probebetrieb: erster Start und was dabei zu prüfen ist](docs/probebetrieb.md)
- [Abnahme je Meilenstein](docs/abnahme.md)
- [CI: Regeln, Jobs und Image-Tags](docs/ci.md)
- [Teststrategie](docs/teststrategie.md)
- [Entscheidungen](docs/adr/)
- [Änderungsprotokoll](CHANGELOG.md)
- [Mitarbeiten: Commits, Branches, Stil](CONTRIBUTING.md)
