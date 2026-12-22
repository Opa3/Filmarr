# Architektur und Modulgrenzen

Was Filmarr ist, steht im [README](../README.md). Diese Seite beschreibt,
wie es im Code abgebildet ist und welche Regeln gelten, damit mehrere Arbeitspakete parallel
entstehen können, ohne sich in die Quere zu kommen.

## Ein Prozess, ein Container

```
Browser ──> FastAPI ──> /api/v1/...      REST-API (JSON, OpenAPI unter /api/docs)
                   ├──> /healthz         Lebenszeichen für Healthcheck und Monitoring
                   └──> alles andere     gebaute Oberfläche (Single-Page-App)
```

Das Backend liefert die gebaute Oberfläche selbst aus. Unbekannte Pfade bekommen die
`index.html` der Oberfläche, unbekannte Pfade unter `/api/` bleiben ein JSON-404. Filmarr
braucht nur den Ordner `/config` und fasst keine Mediendateien an: Alles, was mit Filmen und
Serien geschieht, tun die Dienste, Filmarr spricht mit ihren APIs.

## Backend (`backend/src/filmarr/`)

| Modul | Aufgabe | Darf importieren |
| --- | --- | --- |
| `config.py` | Einstellungen aus Umgebungsvariablen (nur Port, Pfade, Logging) | – |
| `logging.py` | Logging, Maskierung von Zugangsdaten | – |
| `discovery.py` | Findet die Module eines Pakets von selbst (siehe unten) | – |
| `db/` | Engine, Sitzungen, ORM-Modelle, Migrationen | `config`, `discovery` |
| `core/` | Fachlogik. Heute: Einstellungen (`core/settings/`), Anmeldung (`core/auth/`), Verlauf (`core/events.py`), Benachrichtigungen (`core/notifications/`, [benachrichtigungen.md](benachrichtigungen.md)), Abgleich mit den Diensten (`core/sync/`, [abgleich.md](abgleich.md)), Titel und ihre Spur (`core/titles/`, [datenmodell.md](datenmodell.md)), Verschlüsselung (`core/crypto.py`), Personen (`core/users.py`) | `db`, `logging`, Schnittstellen aus `integrations` |
| `integrations/` | Adapter zu fremden Diensten | `logging`, `core.types` |
| `jobs/` | Gespeicherte Jobs und Zeitplaner ([jobs.md](jobs.md)), die Jobs selbst in `jobs/handlers/` | `core`, `db`, `context`, `backup`, `connections`, `channels` |
| `context.py` | Was alle Teile der laufenden Anwendung teilen (`AppContext`) | `config`, `core`, `jobs` |
| `backup.py` | Sicherung und Wiederherstellung von Datenbank und Schlüssel ([betrieb.md](betrieb.md)) | `config`, `db.migrate` |
| `restart.py`, `logbuffer.py` | Neustart aus der Oberfläche, Protokoll für die Systemseite | `logging` |
| `api/` | HTTP-Schicht, keine Fachlogik. `api/security.py` schützt alle Routen | alles oben |
| `connections.py` | Baut die Adapter der Dienste aus den gespeicherten Verbindungen; prüft die Dienste und nimmt Webhooks an ([verbindungen.md](verbindungen.md)) | `context`, `core`, `integrations` |
| `channels/` | Die Kanäle der Benachrichtigungen, ein Modul je Kanal, gefunden von selbst ([benachrichtigungen.md](benachrichtigungen.md)). Baut die Adapter aus `integrations/notify/` mit den gespeicherten Einstellungen | `core`, `db`, `context`, `integrations` |
| `demo/` | Die Demo-Welt: alle acht Dienste nachgebaut, für Tests und `FILMARR_DEMO=1` ([abgleich.md](abgleich.md#die-demo-welt)) | `core`, `db`, Schnittstellen aus `integrations` |
| `main.py` | Baut die Anwendung zusammen | alles |
| `__main__.py` | Der Befehl `filmarr`: Server, Sicherung, Wiederherstellung | `config`, `backup`, `restart` |

Regeln:

- `core` kennt weder FastAPI noch HTTP. Es bekommt Adapter übergeben und spricht nur mit den
  Schnittstellen aus `integrations/base.py` und `integrations/*/base.py`.
- Adapter kennen weder die Datenbank noch den Rest von Filmarr (außer `core.types` und
  `logging`). Sie bekommen ihre Verbindungsdaten als Argumente und geben die Datentypen aus
  ihrer `base.py` zurück.
- Außerhalb von `integrations/` importieren nur `connections.py` und `channels/` (für die
  Kanäle der Benachrichtigungen) einen fertigen Adapter, dazu `main.py` den für die Anmeldung
  und den für die Bildserver der Poster. Alle anderen benutzen die Schnittstellen.
- `api` enthält nur Ein- und Ausgabe: Anfrage prüfen, `core` aufrufen, Antwort formen.

Die ersten drei Regeln prüft ein Test an den Importen (`backend/tests/test_architecture.py`).
Schlägt er an, ist der Import zu ändern, nicht die Regel. Passt eine Regel wirklich nicht mehr,
ändert ein Pull Request diese Seite und den Test zusammen und sagt das in seinem Text.

### Was beim Start geschieht

`main.create_app` baut die Anwendung in dieser Reihenfolge: Logging, Sperre auf `/config`
(ein zweites Filmarr auf demselben Ordner startet nicht), eine auf der Systemseite
vorgemerkte Wiederherstellung ([betrieb.md](betrieb.md#wiederherstellen)), Migrationen, Datenbank,
Schlüsseldatei, Einstellungen, Anmeldung, Job-Queue, `AppContext`, Job-Handler anmelden,
Worker starten. Beim Beenden läuft dasselbe rückwärts, auch wenn der Start mittendrin
scheitert: Es bleibt keine Sperre und keine offene Datenbank zurück.

`AppContext` (`context.py`) ist das eine Objekt, das Routen (`ContextDep`) und Job-Handler
(Argument von `register`) bekommen: `config`, `session_factory`, `settings_store`, `cipher`,
`jobs` und `service(...)` für Dinge, die es je Anwendung nur einmal geben darf
([entwicklung.md](entwicklung.md#gemeinsame-dienste)).

### Module melden sich selbst an

Mehrere Threads bauen gleichzeitig an Filmarr. Stellen, an denen sonst jeder dieselbe Liste
ergänzen müsste, sind deshalb Pakete, deren Module von selbst gefunden werden
(`filmarr.discovery.submodules`): Eine neue Datei im Paket genügt, keine gemeinsame Datei
ändert sich ([Entscheidung 0004](adr/0004-module-melden-sich-selbst-an.md)). Module, deren Name
mit `_` beginnt, werden übersprungen (für Hilfen, die kein Eintrag sind).

| Stelle | Ort | Was die Datei anbietet |
| --- | --- | --- |
| Datenbank-Modelle | `db/models/<bereich>.py` | Klassen, die von `Base` erben |
| API-Routen | `api/v1/<ressource>.py` | `router = APIRouter(prefix=…, tags=[…])` |
| Jobs | `jobs/handlers/<bereich>.py` | `register(registry, context)` |
| Einstellungs-Abschnitte | `core/settings/sections/<bereich>.py` | eine Klasse, die von `SettingsSection` erbt |
| Dienst-Adapter | fester Ort je Art, siehe unten | `build(config, *, transport=None)` |
| Ereignisse, die Nachrichten auslösen | `core/notifications/events/<bereich>.py` | `EVENTS = (EventSpec(...), ...)` ([benachrichtigungen.md](benachrichtigungen.md#so-meldet-ein-bereich-seine-ereignisse-an)) |
| Kanäle der Benachrichtigungen | `channels/<kanal>.py` | `build(tools) -> Channel` |
| Übersetzungen | `frontend/src/lib/i18n/messages/<bereich>.de.ts` und `.en.ts` | siehe [entwicklung.md](entwicklung.md#übersetzungen) |

Für jede dieser Stellen zeigt ein Test, dass eine neue Datei läuft, ohne dass eine gemeinsame
Datei geändert wurde (`backend/tests/test_self_registration.py`, `test_discovery.py`,
`integrations/test_registry.py`, `notifications/test_catalog.py`,
`notifications/test_channel_set.py`). Wie man eine solche Datei anlegt, steht in
[entwicklung.md](entwicklung.md).

### Adapter (`integrations/`)

Jede Rolle hat ein eigenes Paket. `base.py` legt die Schnittstelle (ein `Protocol`) und die
ausgetauschten Datentypen fest, daneben liegt ein Modul pro Dienst. Wer den Adapter baut,
schreibt auch die `base.py` seines Pakets.

| Paket | Dienste | Unterprojekt |
| --- | --- | --- |
| `integrations/managers/` | Radarr, Sonarr, [radarr-sonarr.md](radarr-sonarr.md) | FP-05, vorhanden |
| `integrations/portal/` | Seerr, [seerr.md](seerr.md) | FP-06, vorhanden |
| `integrations/mediaserver/` | Jellyfin, [jellyfin.md](jellyfin.md) | FP-07, vorhanden |
| `integrations/subtitles/` | Bazarr, [bazarr.md](bazarr.md) | FP-08, vorhanden |
| `integrations/download_clients/` | SABnzbd, qBittorrent, [download-clients.md](download-clients.md) | FP-09, vorhanden |
| `integrations/indexers/` | Prowlarr, [prowlarr.md](prowlarr.md) | FP-09, vorhanden |
| `integrations/notify/` | Kanäle der Benachrichtigungen, [benachrichtigungen.md](benachrichtigungen.md), und der Webhook von Hermes, [hermes.md](hermes.md#rückmeldungen) | FP-15, FP-13 vorhanden |
| `integrations/identity/` | Keycloak (OpenID Connect), [anmeldung.md](anmeldung.md) | FP-03, vorhanden |
| `integrations/images/` | Bildserver der Poster (TMDB, TheTVDB, fanart.tv), [abgleich.md](abgleich.md#poster) | FP-11, vorhanden |

Der gemeinsame Vertrag aller Dienst-Adapter steht in `integrations/base.py`:

- `ServiceKind`: die acht Arten (`radarr`, `sonarr`, `seerr`, `jellyfin`, `bazarr`, `sabnzbd`,
  `qbittorrent`, `prowlarr`).
- `ConnectionConfig`: eine gespeicherte Verbindung, wie ein Adapter sie bekommt (Adresse,
  Zugangsdaten schon entschlüsselt, `options` je Art). `link_url` ist die Adresse für Links, die
  ein Mensch anklickt.
- `ServiceStatus`: Antwort auf „Ist der Dienst da, und stimmen die Zugangsdaten?“.
- `ServiceAdapter`: was jeder Adapter kann (`kind`, `status()`, `aclose()`, `async with`).
- Fehler: `IntegrationUnavailableError` (nicht erreichbar, Zeitlimit, 5xx),
  `IntegrationRateLimitError` (429, mit `retry_after`), `IntegrationAuthError` (401, 403),
  `IntegrationResponseError` (unerwartete Antwort).

Für alle Adapter gilt:

- Jedes Adapter-Modul bietet `build(config: ConnectionConfig, *, transport=None)`. Gebaut wird
  über `integrations/registry.py`: `build_adapter(config, transport=None)` kennt den Ort jeder
  Art (`ADAPTER_MODULES`) und importiert das Modul erst beim Bauen. Fehlt es noch, kommt
  `AdapterNotAvailableError`; `adapter_available(kind)` fragt vorher. So ist die Reihenfolge
  egal, in der Adapter auf `main` landen, und kein Adapter ändert eine gemeinsame Datei.
- `status()` wirft nicht bei „nicht erreichbar“ oder „Zugangsdaten falsch“, sondern antwortet
  mit `ok=False` und einer Meldung. Alle anderen Methoden werfen die Fehler oben.
- HTTP nur über `integrations/http.py` (`build_client`, `request`, `request_json`). Das sorgt
  für einheitliche Zeitlimits (10 Sekunden für die Verbindung, 30 für die Antwort), folgt keinen
  Weiterleitungen und übersetzt Fehler in die Klassen oben.
- Zurück kommt nur eine Antwort mit 2xx. Eine Umleitung (HTTP 3xx) ist ein
  `IntegrationResponseError` mit dem Satz „the address redirects (HTTP 302), check the address
  and the URL base“: Meist steht eine Anmeldeseite oder ein Proxy vor dem Dienst, und ein
  `POST`, dessen Antwort niemand liest, sähe sonst wie ein Erfolg aus. Ein Adapter prüft das
  nicht mehr selbst.
- Sagt ein Dienst, warum er einen Aufruf ablehnt (HTTP 4xx außer 401, 403 und 429), gibt der
  Adapter `request(..., refusal_message=fn)` mit; `fn(response)` liest den Satz aus der Antwort
  oder gibt `None`. Die Meldung heißt dann `<Dienst>: <Satz> (HTTP 400)`, gekürzt auf 300
  Zeichen und mit maskierten Zugangsdaten. Muster: `refusal_text` in `managers/arr.py`; für
  HTTP 429 gibt es ebenso `rate_limit_message`.
- Fehlermeldungen nennen Dienst und Status, nie die URL. URLs können API-Keys enthalten. Der
  HTTP-Status steht zusätzlich in `status_code` des Fehlers.
- API-Key und Passwort einer Verbindung meldet `build_adapter` für die Log-Maskierung an
  (`register_secret`). Was ein Adapter darüber hinaus an Geheimem bekommt oder erzeugt
  (Sitzungs-Cookies, Tokens aus einer Anmeldung), meldet er selbst an.
- Tests simulieren den Dienst mit `httpx.MockTransport` (Parameter `transport`). Kein Test
  spricht mit einem echten Dienst ([teststrategie.md](teststrategie.md)).
- Eine Schnittstelle darf wachsen, wenn ein Adapter mehr braucht. Die Änderung gehört in
  denselben Pull Request wie der Adapter.
- Datentypen: Zeiten zeitzonenbewusst in UTC, Größen in Bytes, Dauern als `timedelta`, Anteile
  0.0 bis 1.0, Zustände als `StrEnum` mit den Wörtern des Dienstes. Fremde Kennungen heißen
  überall `tmdb_id`, `tvdb_id`, `imdb_id`, die Kennung eines Downloads `download_id`. Kein rohes
  JSON durchreichen.

### Datenbank

- SQLite im WAL-Modus unter `/config/filmarr.db`, Zugriff asynchron über SQLAlchemy.
- Modelle liegen in `db/models/`, eine Datei pro Bereich. Importiert wird aus dem eigenen Modul
  (`from filmarr.db.models.jobs import Job`), das Paket selbst führt keine Namensliste.
- Zeitstempel sind `UTCDateTime` (immer mit Zeitzone UTC), Aufzählungen `StrEnumType` (der Wert
  steht als Text in der Spalte, ein neuer Wert braucht keine Migration). Beide liegen in
  `db/columns.py`.
- Migrationen: `cd backend && uv run alembic revision --autogenerate -m "..."`. Filmarr führt
  sie beim Start selbst aus und legt vor jeder Schemaänderung eine Kopie der Datenbank unter
  `/config/backups/` an. Eine Datenbank einer neueren Version öffnet es nicht
  ([betrieb.md](betrieb.md#zurück-auf-eine-ältere-version)).
- Es gibt genau eine Migrationskette (siehe [CONTRIBUTING.md](../CONTRIBUTING.md)). `0001` ist
  der leere Anfang, `0002` das Fundament.

| Tabelle | Inhalt | Geschrieben von |
| --- | --- | --- |
| `settings` | Einstellungen der Oberfläche, Geheimnisse verschlüsselt ([einstellungen.md](einstellungen.md)) | `core/settings/` |
| `jobs`, `job_schedules` | Job-Queue und Rhythmus der wiederkehrenden Aufgaben ([jobs.md](jobs.md)) | `jobs/` |
| `users` | Wer sich angemeldet hat (Name, Weg, Rolle beim letzten Mal, Anzeigename und Bild aus Keycloak) und was die Person von der Einführung gesehen hat (`seen_hints`, [einfuehrung.md](einfuehrung.md#am-konto-gemerkt)). Die Zeile gewährt nichts, sie ist für die Anzeige und für Funktionen, die eine Person ansprechen | `core/users.py` |
| `events` | Verlauf (unten) | `core/events.py` |
| `connections` | Verbindungen zu den Diensten, eine je Art, Zugangsdaten verschlüsselt, mit dem Stand der letzten Prüfung ([verbindungen.md](verbindungen.md)) | `core/connections/` |
| `notification_deliveries` | Protokoll der Benachrichtigungen: je Ereignis, Kanal und Empfänger eine Zeile mit Status, Fehler und Versuchen | `core/notifications/` |
| `notification_cursors` | Bis zu welchem Ereignis die Benachrichtigungen gelesen haben | `core/notifications/` |
| `push_subscriptions` | Browser, die Web-Push bekommen | `channels/push.py` |
| `titles` | Jeder Film und jede Serie einmal, mit Stand in einem Wort ([datenmodell.md](datenmodell.md)) | `core/titles/`, `core/sync/` |
| `title_instances`, `requests`, `queue_items`, `downloads`, `library_items`, `subtitle_states` | Was Radarr/Sonarr, Seerr, die Queues, SABnzbd/qBittorrent, Jellyfin und Bazarr über die Titel wissen, je Verbindung ([datenmodell.md](datenmodell.md)) | `core/sync/` |
| `sync_states` | Wo jede Quelle des Abgleichs steht, mit Pause nach Fehlern ([abgleich.md](abgleich.md)) | `core/sync/` |

### Verlauf

Wichtige Schritte stehen in der Tabelle `events`. Benachrichtigungen und Rückmeldungen an Hermes
lesen diese Tabelle, deshalb gehört jeder Schritt hinein, der für einen Menschen zählt. Welche
Ereignisse eine Nachricht auslösen, meldet jeder Bereich selbst an
([benachrichtigungen.md](benachrichtigungen.md#so-meldet-ein-bereich-seine-ereignisse-an)).

```python
from filmarr.core.events import record

record(session, "connection.down", "Radarr antwortet nicht", connection_id=connection.id)
record(session, "action.approved", "Anfrage freigegeben", actor=user.actor, title_id=title.id)
await session.commit()      # das Ereignis wird zusammen mit der eigenen Änderung gespeichert
```

- Der Ereignistyp ist `bereich.vorgang` (`connection.down`, `request.created`,
  `release.grabbed`, `system.backup`).
- Jeder **ändernde** Aufruf an einen fremden Dienst (anfragen, freigeben, Release laden, aus der
  Queue entfernen, löschen) wird als `action.*` mit dem Auslöser festgehalten: `actor` ist
  `user:<login>` (`Principal.actor`), `hermes` oder `system`.
- `data` nimmt Einzelheiten als JSON auf. **Nie Zugangsdaten oder Download-Links.**
- `connection_id` und `title_id` sind lose Verweise (Zahlen ohne Fremdschlüssel): Ein Ereignis
  überlebt, wovon es handelt.
- `occurred_at` nur, wenn Filmarr etwas im Nachhinein erfährt (ein Dienst meldet, wann es
  geschah). Sonst trägt das Ereignis die Zeit, zu der es geschrieben wird.
- Kennungen werden nie zweimal vergeben, auch nicht nach dem Löschen: Leser merken sich, bis zu
  welcher Kennung sie gelesen haben.

Lesen: `GET /api/v1/events`, neueste zuerst, mit den Filtern `event_type` (endet er auf einen
Punkt wie `action.`, gilt er für den ganzen Bereich), `actor`, `connection_id`, `title_id`,
`since`, dazu `limit` (bis 500) und `offset`.

### API

- Alles unter `/api/v1`. Ein- und Ausgaben sind Pydantic-Modelle, damit die
  OpenAPI-Beschreibung vollständig ist (`/api/docs`, nach der Anmeldung).
- **Alles unter `/api` ist nur für Admins**, ohne dass eine Route etwas dafür tun muss
  (`api/security.py`). Ohne Anmeldung gehen nur die Routen, die die Anmeldeseite braucht. Ein
  Test geht alle Routen durch und schlägt fehl, wenn eine weitere ohne Anmeldung antwortet
  ([anmeldung.md](anmeldung.md#für-entwickler)).
- `/healthz` antwortet ohne Anmeldung und prüft dabei die Datenbank.
- Fehler haben die Form von FastAPI: `{"detail": "..."}`, bei abgelehnten Eingaben (422) eine
  Liste mit `loc` und `msg`. Texte, die ein Mensch in der Oberfläche liest, sind Deutsch,
  technische Gründe Englisch.

## Oberfläche (`frontend/`)

- SvelteKit 3 mit Svelte 5 (Runes), als statische Single-Page-App gebaut (`adapter-static`).
- Seiten liegen in `src/routes/`, gemeinsam genutzter Code in `src/lib/`. Importe über den
  Alias `#lib/...` brauchen die Dateiendung (`#lib/api/health.ts`).
- Texte nur über `t('schlüssel')` aus `src/lib/i18n/`, immer Deutsch und Englisch. Jeder
  Bereich hat seine zwei Dateien in `src/lib/i18n/messages/`; sie werden von selbst
  zusammengeführt. `t()` nimmt nur Schlüssel an, die es gibt (ein Tippfehler fällt in
  `pnpm check` auf). Tests prüfen, dass beide Sprachen dieselben Schlüssel und Platzhalter haben
  und kein Schlüssel in zwei Bereichen steht.
- Farben nur über die semantischen Klassen aus `src/routes/layout.css` (`bg-surface`,
  `text-fg-muted`, `bg-accent text-accent-fg`, ...). So funktionieren helles und dunkles Design
  ohne Sonderfälle in den Komponenten. Das Aussehen heißt „Graphit“ und ist dasselbe wie in
  AudioARR: ein neutraler Rahmen ohne Verläufe, ohne Leuchten und ohne Weichzeichner, die Farbe
  kommt von den Postern. Die Farbthemen ([oberflaeche.md](oberflaeche.md#farbthemen)) ersetzen
  nur diese Werte; Komponenten ändern dafür nichts.
  - Flächen: `surface` (Grund), `surface-raised` (Karten), `surface-sunken` (Seitenleiste,
    Platzhalter), `surface-hover`. Linien: `border`, `border-strong`. Text: `fg`, `fg-muted`,
    `fg-faint`.
  - `accent` ist die Hauptaktion und der aktive Eintrag. Er hat die Farbe des Textes
    (papierweiß auf Graphit, Tinte auf Papier) und taugt deshalb nicht als Linkfarbe. Links im
    Text bekommen die Klasse `link` (Unterstreichung).
  - Zustände: `ok` (da), `warn` (wartet auf einen Menschen), `info` (Filmarr oder ein Dienst
    arbeitet), `danger` (ein Problem).
  - Diagramme: eine Reihe in `accent`; zwei Reihen, die man unterscheiden muss, in `chart-1`
    (Blau) und `chart-2` (Orange), geprüft auf Farbfehlsichtigkeit und Kontrast in beiden
    Designs; eine dritte, unbestimmte in `fg-faint`. Die Zustandsfarben bleiben den Zuständen.
  - Schriften: Newsreader für Titel (`title-admin` für den Titel einer Seite, `title-section`
    für große Abschnitte), Hanken Grotesk für alles andere. Die Schriftdateien kommen mit dem
    Build, nie von einem Schrift-CDN.
- Poster haben das Seitenverhältnis 2:3.
- Rahmen, Seiten, Bausteine und der Baukasten der Einstellungen: [oberflaeche.md](oberflaeche.md).
  Seiten der Seitenleiste und Reiter der Einstellungen melden sich selbst an
  (`src/lib/admin/pages/`, `src/lib/admin/tabs/`).
