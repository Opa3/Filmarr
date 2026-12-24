# Einstellungen und Zugangsdaten

Über Umgebungsvariablen kommt nur, was vor der Datenbank gebraucht wird (Port, Pfade, Logging,
siehe `backend/src/filmarr/config.py`). Alles andere wird in der Oberfläche eingetragen und in
der Tabelle `settings` gespeichert.

Die Verbindungen zu den Diensten (Radarr, Sonarr, Seerr ...) stehen nicht in den Einstellungen,
sondern in einer eigenen Tabelle (`connections`, [verbindungen.md](verbindungen.md)), weil jede
Verbindung ihren eigenen Stand hat. Ihre Zugangsdaten werden mit demselben Schlüssel
verschlüsselt (`AppContext.cipher`).

Code: `backend/src/filmarr/core/settings/` (Abschnitte und Speicher), `core/crypto.py`
(Verschlüsselung), `api/v1/settings.py` (API).

## Aufbau

Die Einstellungen sind in Abschnitte gegliedert. Jeder Abschnitt ist eine Klasse in einer
eigenen Datei unter `core/settings/sections/` und wird dort von selbst gefunden.

| Abschnitt | Inhalt | Geheim | Erreichbar über |
| --- | --- | --- | --- |
| `general` | `public_url`: Adresse von Filmarr im Browser, zum Beispiel `https://filmarr.example.org`. Sie steht überall, wo Filmarr einen Link auf sich selbst herausgibt (Rückweg von Keycloak, später Benachrichtigungen und Rückmeldungen an Hermes). Leer: aus der Anfrage | – | `/api/v1/settings/general` |
| `auth` | Benutzername des lokalen Admins ([anmeldung.md](anmeldung.md)) | `admin_password_hash`, `api_key_hash`, `session_key` | nur `/api/v1/auth` |
| `oidc` | Keycloak: Aussteller, Client-ID, Name auf dem Knopf, Claim für den Benutzernamen, direkt weiterleiten, bei Keycloak abmelden | `client_secret` | nur `/api/v1/auth` |
| `roles` | Wer über Keycloak hereinkommt: Zuordnung von Gruppen und Rollen aus Keycloak zur Rolle in Filmarr | – | nur `/api/v1/auth` |
| `hermes` | Werkzeuge für den Agenten an oder aus, Seerr-Konto der Anfragen, Sprache der Sätze ([hermes.md](hermes.md)) | – | `/api/v1/settings/hermes` |
| `hermes_access` | Prüfsumme des Tokens an `/mcp` | `token_hash` (nur die Prüfsumme) | nur `/api/v1/hermes/token` |
| `hermes_reports` | Rückmeldungen an Hermes: an oder aus, Adresse der Route, alle Anfragen melden ([hermes.md](hermes.md#rückmeldungen)) | `webhook_secret` | `/api/v1/settings/hermes_reports`, Secret nur `/api/v1/hermes/reports/secret` |
| `problems` | Eingriffe: ab wann ein Download „steht“ (Minuten), „nichts gefunden“ (Stunden), „nicht in Jellyfin“ (Minuten), „Untertitel fehlen“ (Stunden), freier Platz unter dem gewarnt wird (GB, 0 = nie), ob hängende Downloads von selbst ersetzt werden (aus) und nach wie vielen Stunden ([eingriffe.md](eingriffe.md)) | – | `/api/v1/settings/problems` |
| `audioarr` | Schwester-App für Hörbücher ([audioarr.md](audioarr.md)): Adresse (`url`), Öffentliche Adresse für Links (`public_url`, leer = Adresse), Einstellungen an AudioARR weitergeben (`share_settings`, aus, [einstellungen-teilen.md](einstellungen-teilen.md)), Gehörte Hörbücher in die Vorschläge einbeziehen (`audiobooks_in_suggestions`, aus, [vorschlaege-gemeinsam.md](vorschlaege-gemeinsam.md)); Test liest die Version | `api_key` | `/api/v1/settings/audioarr`, Test `POST /api/v1/companions/audioarr/test` |
| `dashboard` | Gesamtübersicht ([gesamtuebersicht.md](gesamtuebersicht.md)): `enabled` (Seite in der Seitenleiste, aus), `new_days` (wie weit „Neu“ zurückreicht, 7) | – | `/api/v1/settings/dashboard` |
| `settings_search` | Suche in den Einstellungen ([unten](#suche-in-den-einstellungen)): auch in den Einstellungen von AudioARR suchen (`other_app`, aus) | – | `/api/v1/settings/settings_search` |
| `updates` | Update-Hinweis ([updates.md](updates.md)): `enabled` (auf neue Versionen hinweisen, aus), `github_token` (optional, nur für ein nicht öffentliches Repository: „Contents: Read-only“); Test liest die Releases und nennt die neueste | `github_token` | `/api/v1/settings/updates`, Test `POST /api/v1/system/update/test` |
| `playback` | Wiedergaben: mitschreiben an oder aus, wie viele Tage Wiedergaben behalten werden (0 = immer) ([wiedergaben.md](wiedergaben.md#einstellungen)) | – | `/api/v1/settings/playback` |
| `quality` | Qualitätsregeln, Standard aus: kleinste und größte Auflösung, Upgrades, größte Größe für Film, Folge und Staffelpaket, Tonsprachen mit Rang, Untertitelsprachen ([qualitaet.md](qualitaet.md#einstellungen)) | – | `/api/v1/settings/quality` |
| `advice` | Rat der KI bei Eingriffen, Standard aus: Knopf „Rat der KI“ an oder aus ([ki.md](ki.md#rat-bei-eingriffen)) | – | `/api/v1/settings/advice` |
| `suggestions` | Vorschläge, Standard aus: Seite „Vorschläge“ an oder aus, wie viele Vorschläge ein Aufruf zeigt, wie viele gesehene Titel das Modell kennt ([ki.md](ki.md#vorschläge-aus-dem-verlauf-und-aus-eigenen-worten)) | – | `/api/v1/settings/suggestions` |
| `ai` | KI: Anbieter, Ersatz bei Fehlern, Key und Modell je Anbieter, Grenzen für Tokens und Kosten; ohne Anbieter geht nie etwas an ein Modell ([ki.md](ki.md)) | alle `*_api_key` | `/api/v1/settings/ai`, Test `POST /api/v1/ai/test` |

Ein neues Feld oder ein neuer Abschnitt braucht keine Migration, nur einen Standardwert. Ein
Feld vom Typ `SecretStr | None` ist automatisch ein Geheimnis.

## Einen Abschnitt anlegen

Eine neue Datei genügt, keine gemeinsame Datei ändert sich:

```python
# backend/src/filmarr/core/settings/sections/hermes.py
from typing import ClassVar

from pydantic import Field, SecretStr

from filmarr.core.settings.base import BaseUrl, SettingsSection


class HermesSettings(SettingsSection):
    section: ClassVar[str] = "hermes"
    exposed: ClassVar[bool] = True

    enabled: bool = False
    webhook_url: BaseUrl = ""
    webhook_secret: SecretStr | None = None
    retries: int = Field(default=3, ge=0, le=10)
```

- `section` ist der Name in der API und der Präfix der Schlüssel in der Tabelle
  (`hermes.enabled`). Er ist Pflicht und einmalig; beides prüft Filmarr beim Start.
- `exposed = True` macht den Abschnitt über die allgemeine API lesbar und änderbar (unten). Ohne
  diese Zeile bleibt er verborgen. So kann ein Abschnitt, der nicht in ein Formular gehört
  (Prüfsummen, Schlüssel), nie versehentlich lesbar werden; er bekommt eigene Routen.
- Jedes Feld hat einen Standardwert. Prüfungen stehen am Feld (`Field(ge=…)`, `BaseUrl` für
  Adressen, `TrimmedStr` für Text ohne Leerzeichen am Rand).
- Unbekannte Felder werden abgelehnt (`extra="forbid"`), ein Abschnitt ist unveränderlich
  (`frozen`).

## Benutzung im Code

```python
store: SettingsStore = context.settings_store      # in Routen: SettingsStoreDep

hermes = store.get(HermesSettings)                 # ohne Datenbankzugriff, mit seinem Typ
secret = hermes.webhook_secret.get_secret_value()  # nur dort, wo es gebraucht wird

await store.update(HermesSettings, {"enabled": True, "webhook_secret": "..."})
hermes.public_dump()                               # {"enabled": True, ..., "webhook_secret_set": True}
store.preview("hermes", {"webhook_url": "..."})    # wie update, speichert aber nichts
```

- `get` liefert immer den aktuellen Stand. Wer Einstellungen braucht, fragt den Speicher bei
  jeder Benutzung neu und hebt den Abschnitt nicht auf; so wirkt eine Änderung sofort.
- `update` ändert nur die genannten Felder. Bei einem Geheimnis löscht `None` oder ein leerer
  Text den gespeicherten Wert. Wer ein Formular speichert, ohne das Token neu einzugeben, lässt
  das Feld einfach weg.
- `preview` ist für „Verbindung testen“ mit Werten aus einem Formular, das noch nicht gespeichert
  ist: Was fehlt (etwa ein nicht neu eingegebenes Token), kommt aus dem gespeicherten Stand.
- `public_dump()` ist die einzige Form, die eine API ausgeben darf. Geheimnisse fehlen darin,
  stattdessen sagt `<feld>_set`, ob ein Wert hinterlegt ist.
- Fehler nennen nur Abschnitt und Feld, nie den abgelehnten Wert (`InvalidSettingError.errors`).

## Schutz der Zugangsdaten

- Geheimnisse werden **verschlüsselt** gespeichert (Fernet: AES mit Integritätsprüfung). Der
  Schlüssel liegt in `/config/secret.key` und wird beim ersten Start erzeugt (Rechte `600`).
- Jedes Geheimnis wird beim Laden und beim Speichern für die **Log-Maskierung** angemeldet
  (`filmarr.logging.register_secret`). Es kann danach in keiner Logzeile und in keinem
  gespeicherten Job-Fehler mehr im Klartext auftauchen.
- Die API gibt Geheimnisse **nie** zurück, auch nicht maskiert.
- Ein Geheimnis geht **nur an den Server, für den es eingegeben wurde** (nächster Absatz).

### Ein Geheimnis bleibt bei seinem Server

Wer eine Adresse ändert, gibt das Geheimnis dazu neu ein, beim Speichern und schon beim Testen.
Sonst könnte jemand mit einem fremden Browser oder dem API-Key eine eigene Adresse eintragen, auf
„Verbindung testen“ drücken und das gespeicherte Token bei sich ablesen. Neu eingeben muss man es,
sobald sich Schema, Name oder Port ändern; ein anderer Pfad auf demselben Server zählt nicht. Fehlt
es, antwortet die API mit 422 am Feld des Geheimnisses. Das gilt für die Verbindungen der Dienste
ebenso ([verbindungen.md](verbindungen.md#api)).

Welche Adresse zu welchem Geheimnis gehört, steht am Abschnitt in `secret_destinations`
(`core/settings/base.py`, die Regel in `core/settings/destinations.py`), für die Oberfläche in
`sentTo` am Feld (`lib/settings/form.ts`). Ein Test verlangt für jedes neue Geheimnis einen Eintrag
oder eine begründete Ausnahme (`tests/test_secret_destinations.py`).

### Was die Verschlüsselung leistet

Eine Kopie der Datenbank allein (zum Beispiel die Kopie vor einer
Migration aus `/config/backups/`, die man zur Fehlersuche weitergibt) enthält keine lesbaren
Zugangsdaten. Wer den ganzen Ordner `/config` lesen kann, hat Schlüssel und Datenbank und damit
auch die Zugangsdaten.

## Sicherung und Verlust des Schlüssels

- `/config` immer als Ganzes sichern: Datenbank und `secret.key` gehören zusammen. Die
  täglichen Sicherungen in `/config/backups/` enthalten beides ([betrieb.md](betrieb.md#sicherungen)).
- Fehlt der Schlüssel oder passt er nicht zur Datenbank, startet Filmarr trotzdem. Die
  betroffenen Geheimnisse gelten dann als nicht gesetzt, das Log nennt sie beim Start, und man
  trägt sie in der Oberfläche neu ein. Alle anderen Einstellungen bleiben erhalten.
- Ist `secret.key` beschädigt, startet Filmarr nicht und nennt die Datei. Sie wird nie
  automatisch überschrieben.
- Ein gespeicherter Wert, der nach einem Update nicht mehr gültig ist, hält den Start nicht
  auf: Das Feld fällt auf seinen Standardwert zurück, das Log nennt es.

## API

Alles unter `/api/v1/settings`, nur für Admins. Sichtbar sind die Abschnitte mit
`exposed = True`.

| Aufruf | Zweck |
| --- | --- |
| `GET /settings` | Alle sichtbaren Abschnitte |
| `GET /settings/{abschnitt}` | Ein Abschnitt; 404 für unbekannte und verborgene |
| `PATCH /settings/{abschnitt}` | Felder ändern. Weggelassene Felder bleiben, ein Geheimnis mit `null` oder `""` wird gelöscht. Antwort: der Abschnitt, wie er jetzt gespeichert ist |

- Abgelehnte Werte ergeben HTTP 422 im Format von FastAPI: `detail[].loc` nennt das Feld
  (`["body", "webhook_url"]`, in einer Liste mit Position: `["body", "rules", 1, "weight"]`),
  `detail[].msg` den Grund. Der abgelehnte Wert steht nie in der Antwort. Die Gründe sind
  Englisch.
- Ein unbekanntes Feld ist ebenfalls eine 422, und dann wird nichts gespeichert, auch die
  gültigen Felder derselben Anfrage nicht.
- Die Suche in den Einstellungen hat zwei Routen außerhalb von `/settings`:
  `GET /api/v1/settings-search/index?lang=de|en` (was die Seiten enthalten, so liest es AudioARR)
  und `GET /api/v1/settings-search/other?lang=de|en` (was die Einstellungen von AudioARR
  enthalten, für das Suchfeld; leer, solange die Suche über beide Apps aus ist), beide für Admins
  und den API-Key ([unten](#suche-in-den-einstellungen)).
- Verbindungstests gehören zu dem Bereich, der die Verbindung kennt: Keycloak unter
  `POST /api/v1/auth/oidc/test` ([anmeldung.md](anmeldung.md)), die Dienste unter
  `/api/v1/connections` ([verbindungen.md](verbindungen.md#api)).

## Suche in den Einstellungen

Über den Reitern steht ein Suchfeld. Wer „Kategorie“ oder „Qualität“ tippt, sieht sofort alle
Einstellungen, Bereiche und Seiten, die dazu passen, mit dem Reiter und dem Bereich davor
(„Verbindungen › Seerr“) und der ersten Zeile der Hilfe darunter. Ein Klick (oder Enter für den
ersten Treffer) öffnet den Reiter, rollt zur Einstellung, umrandet sie kurz und setzt den Cursor
hinein. Mit dem Pfeil nach unten kommt man in die Trefferliste, Esc leert das Feld. Ein
Tastenkürzel dafür gibt es nicht; „Suchen oder springen“ oben (Strg+K) findet weiterhin nur
Seiten und Reiter.

- **Was gefunden wird:** Name und Hilfetext jedes Felds, die Auswahlmöglichkeiten, Überschrift und
  Text jedes Bereichs, die Namen der Reiter. Die Karten der Dienste unter Verbindungen sind über
  den Namen des Dienstes, seinen Zweck und die Wörter „Adresse“, „API-Key“ zu finden. Jedes Wort
  muss einen Wortanfang treffen („kat“ findet „Kategorie“), ab drei Buchstaben auch mitten im
  Wort. Groß- und Kleinschreibung, Umlaute und Akzente spielen keine Rolle. Der Name der
  Einstellung zählt mehr als ihr Bereich, der mehr als der Hilfetext.
- **Eine Liste für alles:** Die Formulare der Seiten (`SectionForm`) werden Feld für Feld aus
  ihrer Definition gelesen; was eine Seite von Hand zeichnet (Dienste, Anmeldung, Rat und Verbrauch
  der KI, Protokoll der Benachrichtigungen), steht als Karte in
  `frontend/src/lib/settings/search/catalog.ts`. `catalog.spec.ts` sieht in die Seiten und
  bricht ab, wenn eine ein Formular zeigt, das dort fehlt. Ein neues Feld mit Namen (`label`) ist
  ohne weiteres Zutun auffindbar. Die Anker sind die Ids der Eingaben (`<abschnitt>-<feld>`) und
  der Karten (`<abschnitt>-title`, bei Karten von Hand die Id der Karte); wer die Adresse mit
  `#<anker>` öffnet, landet ebenso an der Stelle.
- **Auch in AudioARR:** Einstellungen → Verbindungen → „Suche in den Einstellungen“ → „Auch in den
  Einstellungen von AudioARR suchen“ (`settings_search.other_app`, **aus**). Mit der Verbindung zu
  AudioARR (oben auf der Seite) und einer AudioARR-Version, die diese Suche kennt, stehen die
  Treffer von dort unter denen von Filmarr, mit der Überschrift „In den Einstellungen von
  AudioARR“. Ein Klick öffnet AudioARR in einem neuen Tab an derselben Stelle (die Öffentliche
  Adresse von AudioARR wird für den Link genommen). AudioARR sucht umgekehrt genauso in Filmarr.
  Aus oder ohne Verbindung wird AudioARR nicht gefragt; antwortet es nicht, ist nicht erreichbar,
  lehnt es den Key ab oder kennt es die Suche noch nicht, sagt eine Zeile unter den Treffern,
  warum die von dort fehlen. Die eigene Suche bleibt davon unberührt.

**Der Vertrag zwischen den Apps** (in AudioARR derselbe, `audioarr/core/settings_search/index.py`):
`GET /api/v1/settings-search/index?lang=de|en` (Admins und API-Key, funktioniert auch bei
ausgeschalteter Suche) antwortet mit `{app, version, entries[]}`. Ein Eintrag ist
`{id, kind (tab|card|field), tab, group, label, text, keywords, path}`; `path` beginnt mit genau
einem `/` (sonst ist der ganze Index ungültig: Schutz davor, dass ein Link den Host wechselt),
Texte werden auf 120/300/600 Zeichen gekürzt, höchstens 2000 Einträge. Die Einträge entstehen
beim Bauen der Oberfläche: `frontend/src/routes/settings-index.json/+server.ts` schreibt beide
Sprachen als `settings-index.json` neben die Oberfläche, das Backend liest die Datei
(`core/settings_search/index.py`), ohne Bau ist der Index leer. So kann die Liste nicht von dem
abweichen, was die Seiten zeigen. `GET /api/v1/settings-search/other` fragt AudioARR dafür (8
Sekunden Zeit) und antwortet mit `state` `off`, `ok`, `not_set_up`, `unreachable`, `refused`,
`outdated` (404: AudioARR kennt die Suche nicht) oder `invalid`, nie mit einem Fehler.

## Für den Probebetrieb offen

- „Adresse von Filmarr“ hinter dem Reverse-Proxy von YAMS: Stimmt die Redirect-URI, die die
  Anmelde-Einstellungen anzeigen, mit der Adresse überein, unter der man Filmarr öffnet, auch
  ohne dass `public_url` gesetzt ist ([anmeldung.md](anmeldung.md#hinter-einem-reverse-proxy))?
