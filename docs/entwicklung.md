# Entwickeln

## Lokal starten

Voraussetzungen: [uv](https://docs.astral.sh/uv/), Node.js 22 mit pnpm (über `corepack enable`),
für das Image Docker.

```sh
# Backend auf http://localhost:8586, Daten in ./config
cd backend
uv sync
FILMARR_CONFIG_DIR=../config uv run filmarr

# Oberfläche mit Live-Reload auf http://localhost:5173
cd frontend
pnpm install
pnpm dev
```

Die Oberfläche leitet `/api` und `/healthz` an das Backend weiter. Läuft es woanders:
`FILMARR_BACKEND_URL=http://host:8586 pnpm dev`.

Beim ersten Start schreibt das Backend einen Einrichtungscode ins Log („setup code“). Damit legt
man den Admin-Zugang an ([anmeldung.md](anmeldung.md#erster-start)). Für Aufrufe mit `curl`
danach einen API-Key erzeugen und als `X-Api-Key` mitschicken; `/api/docs` zeigt alle Routen.

## Prüfen

```sh
docker build --target check .        # alles, genau wie die CI
scripts/smoke-test.sh filmarr:dev    # nach `docker build -t filmarr:dev .`
```

Einzeln:

```sh
cd backend && uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest
cd frontend && pnpm format && pnpm lint && pnpm check && pnpm test
python -m unittest discover -s scripts -p 'test_*.py' && python scripts/changelog.py check
node --test backend/tests/integrations/transcoder/*.test.js    # Filmarrs Plugin für Tdarr
```

Kein Test spricht mit einem echten Dienst ([teststrategie.md](teststrategie.md)).

## Wo ein neues Modul hingehört

Diese Stellen sind so gebaut, dass eine neue Datei genügt und keine gemeinsame Liste zu ändern
ist ([architektur.md](architektur.md#module-melden-sich-selbst-an)).

| Was | Wohin | Was die Datei braucht |
| --- | --- | --- |
| Tabelle | `backend/src/filmarr/db/models/<bereich>.py` | Klassen, die von `filmarr.db.base.Base` erben. Dazu eine Migration (unten). |
| Migration | `backend/src/filmarr/db/migrations/versions/` | `uv run alembic revision --autogenerate -m "..."`, Nummer = nächste freie auf `main`. |
| API-Routen | `backend/src/filmarr/api/v1/<ressource>.py` | `router = APIRouter(prefix="/…", tags=["…"])`, siehe „API-Modul“. |
| Jobs | `backend/src/filmarr/jobs/handlers/<bereich>.py` | `register(registry, context)`, siehe [jobs.md](jobs.md#einen-job-anlegen). |
| Einstellungen | `backend/src/filmarr/core/settings/sections/<bereich>.py` | Eine Klasse, die von `SettingsSection` erbt, siehe [einstellungen.md](einstellungen.md#einen-abschnitt-anlegen). |
| Dienst-Adapter | fester Ort je Art (`integrations/registry.py`) | `build(config, *, transport=None)`, siehe „Adapter“. |
| Seite in der Seitenleiste | `frontend/src/lib/admin/pages/<seite>.ts` | `export default { route, label, icon, group, order } satisfies NavEntry`, siehe [oberflaeche.md](oberflaeche.md#eine-seite-oder-einen-reiter-anlegen). |
| Reiter der Einstellungen | `frontend/src/lib/admin/tabs/<reiter>.ts` | `export default { route, label, order } satisfies SettingsTab`. |
| Abschnitt der Einstellungen in der Oberfläche | `frontend/src/lib/<bereich>/<abschnitt>.ts` | Ein `SectionDef` für `SectionForm`, siehe [oberflaeche.md](oberflaeche.md#einstellungen). |
| Texte der Oberfläche | `frontend/src/lib/i18n/messages/<bereich>.de.ts` und `<bereich>.en.ts` | Siehe „Übersetzungen“. |
| Eintrag im Änderungsprotokoll | `changelog.d/<kurzname>.md` | Siehe [changelog.d/README.md](../changelog.d/README.md). |

Fachlogik gehört nach `core/<bereich>/` (ohne FastAPI und ohne HTTP), die Seite der Doku nach
`docs/<bereich>.md`. Die Grenzen zwischen den Modulen prüft ein Test
([architektur.md](architektur.md#backend-backendsrcfilmarr)).

### API-Modul

```python
# backend/src/filmarr/api/v1/titles.py
from fastapi import APIRouter
from pydantic import BaseModel

from filmarr.api.deps import ContextDep, CurrentUserDep, SessionDep
from filmarr.core.events import record

router = APIRouter(prefix="/titles", tags=["titles"])


class TitleOut(BaseModel):
    id: int
    name: str


@router.get("")
async def list_titles(session: SessionDep) -> list[TitleOut]: ...


@router.post("/{title_id}/refresh", status_code=202)
async def refresh(
    title_id: int, session: SessionDep, user: CurrentUserDep, context: ContextDep
) -> None:
    await context.jobs.enqueue("sync.title", {"title_id": title_id}, session=session)
    record(session, "action.refresh", "Titel neu einlesen", actor=user.actor, title_id=title_id)
    await session.commit()
```

- Der Pfad wird `/api/v1/titles`. Die Route ist ohne weiteres Zutun nur für Admins
  ([anmeldung.md](anmeldung.md#für-entwickler)).
- Was eine Route braucht, kommt aus `api/deps.py`: `SessionDep` (Datenbank), `CurrentUserDep`
  (wer fragt), `ContextDep` (alles Gemeinsame), `SettingsStoreDep`, `JobsDep`, `CipherDep`,
  `SettingsDep` (Umgebung: Pfade, Port).
- Ein- und Ausgaben sind Pydantic-Modelle. Eine Route enthält keine Fachlogik: Anfrage prüfen,
  `core` aufrufen, Antwort formen.
- Ein Modul ohne `router` im Paket ist erlaubt (gemeinsame Modelle), es wird dann nicht
  eingebunden.

### Adapter

Der Vertrag steht in [architektur.md](architektur.md#adapter-integrations). Das kleinste
Beispiel eines Adapter-Moduls ist `backend/tests/integrations/fake_adapter.py`: eine Funktion
`build`, eine Klasse mit `kind`, ein `status()`, das bei einem nicht erreichbaren Dienst nicht
wirft, und HTTP nur über `integrations/http.py`.

```python
# backend/src/filmarr/integrations/managers/radarr.py
def build(
    config: ConnectionConfig, *, transport: httpx.AsyncBaseTransport | None = None
) -> Radarr:
    return Radarr(config, transport=transport)
```

- Der Ort jeder Art steht fest (`ADAPTER_MODULES` in `integrations/registry.py`). Liegt das
  Modul dort, findet `build_adapter` es; an der Registry ändert sich nichts.
- Die Schnittstelle der Rolle und ihre Datentypen stehen in der `base.py` des Pakets.
- Tests liegen unter `backend/tests/integrations/<paket>/`, die nachgebauten Antworten des
  Dienstes als bereinigte JSON-Dateien in `fixtures/` daneben. Jedes Testverzeichnis braucht
  eine leere `__init__.py`.
- Ein Test, der einen Adapter braucht, den es noch nicht gibt, trägt ihn für die Dauer des Tests
  ein: `monkeypatch.setitem(ADAPTER_MODULES, ServiceKind.RADARR, "tests.integrations.fake_adapter")`.

### Gemeinsame Dienste

Etwas, das es je Anwendung nur einmal geben darf und an mehreren Stellen gebraucht wird (ein
Zwischenspeicher, ein Client, der Verbindungen offen hält), entsteht über `context.service`:

```python
def build_poster_cache(context: AppContext) -> PosterCache:
    return PosterCache(context.config.config_dir / "posters")

cache = context.service(build_poster_cache)     # überall dieselbe Instanz
```

Die Instanz entsteht beim ersten Aufruf. Hat sie `aclose()`, wird es beim Beenden von Filmarr
aufgerufen, die zuletzt gebaute zuerst; dabei ist die Datenbank noch offen. So kommt ein neuer
Dienst dazu, ohne dass `main.py` geändert wird.

### Verlauf schreiben

Jeder Schritt, der für einen Menschen zählt, und jeder ändernde Aufruf an einen Dienst gehört
in den Verlauf: `record(session, "bereich.vorgang", "Text", actor=user.actor)`. Regeln und
Beispiele: [architektur.md](architektur.md#verlauf).

### Migrationen

```sh
cd backend
FILMARR_CONFIG_DIR=../config uv run alembic revision --autogenerate -m "add connections"
```

Die Datei heißt `<nummer>_<kurzname>.py`, die Nummer ist vierstellig und fortlaufend. Die
erzeugte Migration durchlesen: Unsere Spaltentypen stehen dort als einfache SQL-Typen
(`sa.DateTime()`, `sa.String(length=…)`), Migrationen importieren keinen Anwendungscode. Tests
prüfen, dass die Migrationen genau das anlegen, was die Modelle beschreiben, dass es ein
einziges Ende gibt und dass sich alles zurück- und wieder vorspielen lässt.

### Übersetzungen

Deutsch ist die Referenz. Eine deutsche Datei meldet ihre Schlüssel selbst an:

```ts
// frontend/src/lib/i18n/messages/verbindungen.de.ts
const messages = {
	'connections.title': 'Verbindungen',
	'connections.count': '{count} Dienste verbunden'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
```

Die englische Datei muss dieselben Schlüssel haben, das prüft schon der Typ:

```ts
// frontend/src/lib/i18n/messages/verbindungen.en.ts
import type de from './verbindungen.de.ts';

const messages: Record<keyof typeof de, string> = {
	'connections.title': 'Connections',
	'connections.count': '{count} services connected'
};

export default messages;
```

Schlüssel beginnen mit dem Bereich (`connections.…`), damit zwei Bereiche nie denselben
Schlüssel benutzen. Ausnahme: der Name eines Jobs, `job.<art>` (siehe
[oberflaeche.md](oberflaeche.md#systemseite)). Mehrzahlformen gibt es nicht: Sätze so bauen, dass sie mit jeder Zahl
stimmen, oder zwei Schlüssel anlegen.

## Tests schreiben

Regeln und Ebenen: [teststrategie.md](teststrategie.md). Was `backend/tests/` schon mitbringt:

| Hilfe | Wofür |
| --- | --- |
| Fixture `client` | Die ganze Anwendung im selben Prozess, angemeldet mit einem API-Key |
| Fixture `signed_in` | Dieselbe Anwendung, im Browser angemeldet als Admin. Für alles, was der API-Key nicht öffnet |
| Fixture `anonymous_client` | Dieselbe Anwendung ohne Anmeldung |
| Fixture `app` | Die gestartete Anwendung selbst: `app.state.context`, `app.state.settings_store`, `app.state.jobs`, `app.state.auth` |
| Fixtures `session_factory`, `session` | Eine frisch migrierte Datenbank ohne Anwendung, für Tests von `core` |
| Fixture `settings` | Die Umgebung des Tests: eigener Ordner `/config` unter `tmp_path` |
| Fixture `drop_in` | `drop_in(paket, "name", quelltext)`: als läge eine neue Datei im Paket. Für Stellen, an denen sich Module selbst anmelden |
| `tests.support.running(settings)` | Die Anwendung von Start bis Stopp, für Tests, die einen eigenen Start brauchen (nach `drop_in`, Neustart) |
| `tests.support.job_done(queue, id)` | Wartet, bis der Worker der laufenden Anwendung einen Job beendet hat |
| `tests.support.wait_for(bedingung)` | Wartet auf etwas, das im Hintergrund geschieht, und schlägt fehl, statt zu hängen |
| `tests/auth/keycloak.py` | Ein simuliertes Keycloak für Anmeldungen |
| `tests/integrations/fake_adapter.py` | Ein Adapter nach Vertrag, als Vorlage und für Tests ohne echten Adapter |

- Tests warten nie mit festen Pausen. Wer auf den Hintergrund warten muss, nimmt die Hilfen
  oben.
- Was die Anwendung ins Log schreibt, liest ein Test mit `capsys` (das Log geht nach stdout),
  und zwar in einem Test, der die Anwendung selbst startet (`running`).
- Auch Tests werden von `mypy --strict` geprüft.

## Fallstricke

- Svelte 5: Eine Variable nie `state`, `derived`, `effect` oder `props` nennen, wenn in der
  Datei Runes benutzt werden. Ein `$state`-Objekt lässt sich nicht mit `structuredClone`
  kopieren.
- Ein Raster ohne `grid-cols-*` hat eine Spalte, die mit ihrem Inhalt wächst. Steht darin eine
  Zeile, die nicht umbrechen darf (`truncate`), bekommt das Raster `grid-cols-[minmax(0,1fr)]`.
- `resolve(route)` mit einer Variablen, deren Typ alle Routen sind, lässt sich ab etwa 25 Routen
  nicht mehr übersetzen. Für Einträge der Seitenleiste `resolve(anyRoute(route))` nehmen.
- Den Titel im Tab nur über `PageHeader` oder `providePageTitle` setzen, kein eigenes
  `<svelte:head><title>` in einer Seite ([oberflaeche.md](oberflaeche.md#regeln)).
- Ein Python-Modul in einem Paket nicht `types.py` oder `secrets.py` nennen, wenn daneben die
  gleichnamigen Module der Standardbibliothek gebraucht werden.
- FastAPI hält eingebundene Router seit 0.166 als eigene Einträge in `app.routes`. Wer alle
  Routen durchgehen will, nimmt `fastapi.routing.iter_route_contexts(app.routes)`
  (Beispiel in `backend/tests/test_api_protection.py`).
- Ein Abschnitt der Einstellungen wird nicht aufgehoben: `store.get(...)` bei jeder Benutzung
  neu aufrufen, sonst wirkt eine Änderung aus der Oberfläche erst nach einem Neustart.
- `JobWorker.run_until_idle()` nie auf dem Worker der laufenden Anwendung aufrufen
  ([jobs.md](jobs.md#tests)).
- In Shell-Skripten mit `set -o pipefail` nie in einen Leser pipen, der früh aufhört
  (`grep -q`, `head`): Der Schreiber endet dann je nach Zufall mit SIGPIPE, und die Prüfung
  scheitert ab und zu. Erst in eine Variable lesen, dann darin suchen (`container_log` in
  `scripts/smoke-test.sh`).
