# 0001 – Tech-Stack

Datum: 09.12.2026 · Stand: angenommen

## Ausgangslage

Filmarr soll „wie AudioARR, nur für Filme und Serien“ sein. Der Stack von AudioARR hat sich
bewährt. Filmarr läuft als ein Container neben den Diensten auf
YAMS, für wenige Nutzer.

## Entscheidung

Derselbe Stack wie AudioARR:

| Bereich | Wahl |
| --- | --- |
| Backend | Python 3.13, FastAPI, Pydantic, httpx, durchgehend asynchron |
| Datenbank | SQLite im WAL-Modus, SQLAlchemy 2 (asynchron über aiosqlite), Alembic |
| Jobs | Eigene Queue in SQLite, Worker im selben Prozess |
| Oberfläche | Svelte 5 mit SvelteKit 3, statisch gebaut und vom Backend ausgeliefert, Tailwind CSS 4 |
| Container | Ein Image, Multi-Stage-Build, Anwendung läuft nicht als root (PUID/PGID) |
| Werkzeuge | uv, ruff, mypy (strict), pytest · pnpm, prettier, eslint, svelte-check, vitest |

## Begründung

- Filmarr rechnet nichts selbst. Es wartet auf andere Dienste und führt zusammen, was sie
  melden. Dafür ist asynchrones Python schnell genug.
- Derselbe Stack heißt: Bausteine, Regeln und Erfahrungen aus AudioARR gelten weiter, und wer
  das eine kennt, findet sich im anderen zurecht
  ([0002](0002-verhaeltnis-zu-audioarr.md)).
- SQLite braucht keinen zweiten Container und lässt sich als eine Datei sichern. Filmarr hält
  nur, was die Dienste nicht selbst wissen (Verbindungen, Verlauf, den zusammengeführten Stand
  der Titel); das bleibt klein.
- Eine eigene Job-Queue in SQLite vermeidet Redis. Jobs überleben Neustarts.

## Folgen

- Ein Prozess: Zeitplaner und Worker laufen im selben Prozess wie die API.
- SQLite erlaubt nur einen Schreiber gleichzeitig. Schreibvorgänge bleiben kurz.
- Anders als AudioARR braucht das Image kein ffmpeg und Filmarr keinen Medienordner.
