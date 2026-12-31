# Verbindungen

Filmarr spricht mit acht Diensten: Seerr, Radarr, Sonarr, SABnzbd, qBittorrent, Prowlarr,
Jellyfin und Bazarr, und nur zum [Verkleinern](verkleinern.md) wahlweise mit Tdarr. Tdarr fehlt
deshalb im Einrichtungs-Assistenten und gilt nirgends als vergessen. Jeder Dienst ist eine **Verbindung**: Adresse, Zugangsdaten und ein paar
Optionen. Von jedem Dienst gibt es genau eine Verbindung: Filmarr rechnet mit einer Instanz je
Dienst.

Die Schwester-App AudioARR ist keine dieser Verbindungen. Sie hat nur einen Abschnitt der Einstellungen und einen Kasten unter den Karten ([audioarr.md](audioarr.md)).

Code: `backend/src/filmarr/core/connections/` (Speicher, Arten, Überwachung, Webhooks),
`backend/src/filmarr/connections.py` (die eine Stelle, die Adapter baut),
`backend/src/filmarr/api/v1/connections.py`, `backend/src/filmarr/api/hooks.py`,
`backend/src/filmarr/jobs/handlers/connections.py`. In der Oberfläche: Einstellungen →
Verbindungen (`frontend/src/routes/settings/connections/`, `frontend/src/lib/connections/`).

## Die Arten

| Art | Anmeldung | Üblicher Port | Optionen | Webhooks |
| --- | --- | --- | --- | --- |
| `seerr` | API-Key | 5055 | keine | ja |
| `radarr` | API-Key | 7878 | keine | ja |
| `sonarr` | API-Key | 8989 | keine | ja |
| `sabnzbd` | API-Key | 8080 | `categories` | nein |
| `qbittorrent` | API-Key (ab qBittorrent 5.2, hat Vorrang) oder Benutzer und Passwort, oder nichts (Adresse auf der Freigabeliste von qBittorrent) | 8080 | `categories` | nein |
| `prowlarr` | API-Key | 9696 | keine | nein |
| `jellyfin` | API-Key | 8096 | keine | ja |
| `bazarr` | API-Key | 6767 | keine | nein |
| `tdarr` | API-Key, wenn in Tdarr die Anmeldung an ist, sonst nichts | 8266 | keine | nein |

Der Katalog steht in `core/connections/kinds.py` und kommt über `GET
/api/v1/connections/kinds` in die Oberfläche (Reihenfolge der Karten, Port im Formular, ob der
Adapter da ist, das Schema der Optionen). Was Filmarr mit einem Dienst tut und wo dessen API-Key
steht, sind Texte der Oberfläche.

**Optionen** sind je Art ein Pydantic-Modell: Falsche Werte werden nicht gespeichert (422).
`categories` (SABnzbd, qBittorrent) sind die Kategorien des Download-Clients, die zu Filmen und
Serien gehören; Filmarr lässt alle anderen in Ruhe. Leer heißt: die Kategorien, die Radarr und
Sonarr bei sich für diesen Client eingetragen haben (das löst der Abgleich auf, FP-11). Braucht
ein Bereich eine weitere Option, kommt sie in `kinds.py`.

## Was gespeichert wird

Tabelle `connections` (Migration `0003`), eine Zeile je Art:

| Spalte | Inhalt |
| --- | --- |
| `kind`, `name` | Art (eindeutig) und Name, Vorgabe ist der Name des Dienstes |
| `base_url` | wie Filmarr den Dienst erreicht (`http://` oder `https://`, ohne Schrägstrich am Ende) |
| `public_url` | Adresse für Links, die ein Mensch anklickt; leer: `base_url` |
| `username`, `api_key`, `password` | Zugangsdaten; Schlüssel und Passwort verschlüsselt (`core/crypto.py`) |
| `options` | Optionen der Art (JSON) |
| `enabled` | abgeschaltet heißt: Filmarr fragt den Dienst nicht und gibt ihn nicht heraus |
| `webhook_secret` | verschlüsselt; damit weist sich der Dienst bei Webhooks aus |
| `state`, `checked_at`, `last_ok_at`, `failures`, `version`, `instance_name`, `last_error` | Stand der letzten Prüfung |
| `last_webhook_at` | wann der Dienst zuletzt einen Webhook geschickt hat |

Zugangsdaten kommen nie über die API zurück, die Antwort sagt nur `api_key_set` und
`password_set`. Entschlüsselte Werte meldet Filmarr bei der Maskierung der Logs an
(`register_secret`). Passt ein gespeicherter Wert nicht mehr zum Schlüssel in
`/config/secret.key`, steht die Verbindung auf „Zugang abgelehnt“ mit dem Hinweis, die
Zugangsdaten neu einzugeben.

Kennungen werden nie zweimal vergeben. Andere Tabellen verweisen später auf `connections.id`.

**Löschen** bleibt erlaubt. Was andere Tabellen über die Verbindung wissen, räumen sie selbst
auf: **Der Abgleich (FP-11) muss beim Löschen einer Verbindung aufräumen** (oder beim nächsten
Lauf merken, dass sie fehlt). Die Oberfläche bietet zuerst „Abschalten“ an, das behält alles.
Der Verlauf behält seine Einträge, `events.connection_id` ist ein loser Verweis.

## API

Alles unter `/api/v1/connections`, nur für Admins.

| Aufruf | Zweck |
| --- | --- |
| `GET /kinds` | Katalog der Arten |
| `GET ""` | alle Verbindungen in der Reihenfolge der Arten |
| `POST ""` | anlegen (201); 409, wenn die Art schon eine hat; 422 bei falschen Werten |
| `GET /{id}` | eine Verbindung |
| `PATCH /{id}` | ändern: Weggelassenes bleibt; ein Geheimnis, `public_url` oder `username` als `null` oder `""` wird gelöscht; `{"enabled": false}` schaltet ab. Führt `base_url` zu einem anderen Server (Schema, Name oder Port), gehören Schlüssel und Passwort dazu, sonst 422 am Feld ([warum](einstellungen.md#ein-geheimnis-bleibt-bei-seinem-server)) |
| `DELETE /{id}` | löschen (204) |
| `POST /test` | Werte prüfen, bevor sie gespeichert werden; speichert nichts |
| `POST /{id}/test` | ohne Body: die gespeicherte Verbindung jetzt prüfen und den Stand speichern. Mit Änderungen im Body: diese prüfen (ein weggelassenes Geheimnis ist das gespeicherte, mit derselben Regel für einen anderen Server), nichts speichern |
| `GET /{id}/webhook` | Pfad und Geheimnis für den Webhook des Dienstes, zum Kopieren |
| `POST /{id}/webhook/renew` | neues Geheimnis; das alte gilt sofort nicht mehr |
| `POST /{id}/webhook/install` | Filmarrs Webhook im Dienst eintragen (Radarr, Sonarr, Seerr), siehe unten; 404 für andere Arten |

Ein Test antwortet wie `ServiceStatus` (`ok`, `version`, `instance_name`, `message`,
`auth_failed`) und dazu mit `state`: `no_adapter` heißt „diese Version von Filmarr kann mit dem
Dienst noch nicht sprechen“ (Hinweis „Adapter folgt“ statt eines Fehlers).

Anlegen, Ändern, Ab- und Einschalten und Löschen stehen im Verlauf (`connection.created`,
`connection.changed`, `connection.disabled`, `connection.enabled`, `connection.deleted`,
`connection.webhook_renewed`) mit der Person, die es tat. Ein eingetragener Webhook steht als
`action.webhook_installed` im Verlauf, weil er etwas in einem anderen Dienst ändert.

## Überwachung

Der Job `connections.check` läuft alle zwei Minuten und prüft jede eingeschaltete Verbindung,
die fällig ist (`ServiceAdapter.status()`, höchstens 60 Sekunden). Nach dem Anlegen, nach einer
Änderung von Adresse, Zugangsdaten oder Optionen und nach dem Einschalten prüft er die
Verbindung sofort.

| Stand | Bedeutung | Nächste Prüfung |
| --- | --- | --- |
| `unknown` | noch nicht geprüft | sofort |
| `ok` | erreichbar, Zugangsdaten stimmen | nach 2 Minuten |
| `down` | nicht erreichbar, Zeitlimit, Serverfehler, falscher Dienst an der Adresse | nach 2, 4, 8, 16, dann alle 30 Minuten |
| `auth_failed` | der Dienst lässt Filmarr nicht herein (Zugangsdaten, Freigabeliste) | nach 30 Minuten; nochmal versuchen hilft erst nach einer Änderung |
| `no_adapter` | Filmarr kennt den Dienst noch nicht | nach 2 Minuten |

In den Verlauf kommt nur ein Wechsel zwischen „geht“ und „geht nicht“: `connection.down`
(„Radarr ist nicht erreichbar“, „Radarr lässt Filmarr nicht herein“) und `connection.up`
(„Radarr ist wieder erreichbar“). `data` hat `kind`, `name` und `state`, bei `connection.down`
dazu `error`. Benachrichtigungen (FP-15) lesen diese Einträge. Die Version, die der Dienst zuletzt gemeldet hat, bleibt stehen, solange er weg ist.

`down` und `auth_failed` unterscheidet `ServiceStatus.auth_failed`, das jeder Adapter setzt
(`ServiceStatus.failed(error)` in `integrations/base.py`).

## Webhooks

Radarr, Sonarr, Seerr und Jellyfin (mit dem Webhook-Plugin) können Filmarr von sich aus
Bescheid geben. Webhooks machen Filmarr nur schneller: Ohne sie findet der regelmäßige Abgleich
dasselbe etwas später.

**Adresse:** `<Adresse von Filmarr>/api/hooks/<art>`, also zum Beispiel
`http://filmarr:8586/api/hooks/radarr`. Die Adresse von Filmarr ist die, unter der der Dienst
Filmarr erreicht; das kann eine andere sein als im Browser.

**Absender prüfen:** Die Route ist ohne Anmeldung erreichbar (`PUBLIC_API_PREFIXES` in
`api/security.py`). Der Dienst schickt das Geheimnis seiner Verbindung in der Kopfzeile
`Authorization`, auf eine dieser Arten:

- `Authorization: Bearer <Geheimnis>`: Seerr („Authorization Header“), das Webhook-Plugin von
  Jellyfin (Header der „Generic Destination“), neuere Radarr und Sonarr (Header).
- HTTP Basic mit dem Geheimnis als Passwort, Benutzername beliebig (Vorschlag `filmarr`):
  Radarr und Sonarr (Felder „Username“ und „Password“ des Webhooks).

Das Geheimnis steht nie in der Adresse: Radarr und Sonarr zeigen die Adresse jedem, der ihre
Einstellungen öffnet, und Proxys schreiben sie ins Log. Verglichen wird in konstanter Zeit.
Fehlt das Geheimnis, ist es falsch, gibt es die Verbindung nicht oder liest Filmarr von dieser
Art keine Webhooks, antwortet Filmarr immer gleich: `401 {"detail": "not allowed"}`.

**Was dann geschieht:** Der Body darf höchstens 1 MiB groß sein (sonst 413) und muss ein
JSON-Objekt sein (sonst 400). Filmarr merkt sich den Zeitpunkt (`last_webhook_at`), der Adapter
liest die Nachricht (`parse_webhook`), und alle Empfänger, die sich für die Art angemeldet
haben, bekommen sie. Kann der Adapter die Nachricht nicht lesen (bei Seerr: nicht mit Filmarrs
Vorlage gemacht), antwortet Filmarr 400. Eine Nachricht, die Filmarr nicht braucht (bei
Jellyfin ein anderes Ereignis), wird mit 204 angenommen und nicht weitergegeben. Webhooks
einer abgeschalteten Verbindung werden angenommen und nicht weitergegeben. Antwort im Erfolg:
204.

Kein Verlaufseintrag je Webhook: Jellyfin meldet jede Wiedergabe, das wäre zu viel. Was für
einen Menschen zählt, schreiben die Empfänger (der Abgleich) in den Verlauf.

**Einrichten im Dienst:**

Am einfachsten mit dem Knopf „In Radarr eintragen“ (ebenso Sonarr, Seerr) auf der Karte der
Verbindung. Er ruft `POST /api/v1/connections/{id}/webhook/install` mit `address`, der Adresse,
unter der der Dienst Filmarr erreicht (leer: die aus Einstellungen → Allgemein, sonst die der
Anfrage). Die Antwort sagt `ok`, eine `message` und `url`; scheitert es am Dienst, kommt das
als `ok: false` mit seinem Grund, nicht als Fehler.

- Radarr und Sonarr: Filmarr legt über `create_webhook` des Adapters einen Webhook „Filmarr“
  an, Methode POST, Username `filmarr`, Password = Geheimnis. Ein früherer Eintrag mit dem
  Namen „Filmarr“ oder derselben Adresse wird dabei ersetzt (die Dienste wollen eindeutige
  Namen), andere Einträge bleiben. Beim Speichern ruft der Dienst die Adresse einmal mit einem
  Test-Ereignis auf und lehnt ab, wenn Filmarr dort nicht antwortet; dann ist die Adresse die
  falsche. Von Hand: Einstellungen → Connect → Webhook, dieselben Werte.
- Seerr: über `install_webhook(url, authorization="Bearer <Geheimnis>")` des Adapters, siehe
  [seerr.md](seerr.md#webhook). Ruft Seerrs einziger Webhook schon eine andere Adresse auf,
  ändert Filmarr nichts und antwortet mit `in_use: true`; die Oberfläche fragt dann, ob er
  ersetzt werden soll (`replace: true`).
- Jellyfin: Webhook-Plugin von Hand, siehe
  [jellyfin.md](jellyfin.md#ereignisse-über-das-webhook-plugin). Die Karte zeigt Adresse und
  Kopfzeile zum Kopieren.

## Die Seite

Einstellungen → Verbindungen (`frontend/src/routes/settings/connections/`, Bausteine in
`frontend/src/lib/connections/`, Aufrufe in `frontend/src/lib/api/connections.ts`). Eine Karte je
Art, in der Reihenfolge des Katalogs:

- **Ohne Verbindung:** wofür Filmarr den Dienst braucht, wo der API-Key steht, Knopf
  „Einrichten“.
- **Mit Verbindung:** Stand als Etikett (Verbunden, Wird geprüft, Nicht erreichbar, Zugang
  abgelehnt, Adapter folgt, Abgeschaltet), die gemeldete Version groß, wann zuletzt geprüft, die
  Adresse als Link (`link_url`), bei einem Fehler der letzte Fehler und seit wann. Knöpfe
  „Bearbeiten“, „Jetzt prüfen“ (`POST /{id}/test` ohne Body) und „Abschalten“. Eine abgeschaltete
  Verbindung bietet „Einschalten“ und „Löschen“ (mit zweitem Knopf); gelöscht wird also erst nach
  dem Abschalten.
- **Dialog** zum Einrichten und Bearbeiten: Adresse, API-Key (mit dem Satz, wo er steht), bei
  qBittorrent Benutzer und Passwort, bei SABnzbd und qBittorrent die Kategorien, Name und Adresse
  für Links. „Verbindung testen“ prüft die Werte im Formular, gespeichert oder nicht.
- **Webhook** (Radarr, Sonarr, Seerr, Jellyfin), aufklappbar: wann zuletzt einer kam, die Adresse
  von Filmarr, wie der Dienst sie erreicht (vorbelegt mit Einstellungen → Allgemein, sonst der
  Adresse im Browser), Webhook-Adresse und Geheimnis zum Kopieren (Radarr und Sonarr als
  Benutzer und Passwort, sonst als Kopfzeile), „In … eintragen“ und „Neues Geheimnis“ (mit
  zweitem Knopf). Das Geheimnis holt die Seite erst beim Aufklappen.

Oben auf der Seite öffnet „Einrichtungs-Assistent öffnen“ den Assistenten, der die Dienste der
Reihe nach durchgeht ([einfuehrung.md](einfuehrung.md)). Er zeigt dieselben Teile: das Formular
(`ConnectionForm`, im Dialog `ConnectionDialog`), die Karte und den Webhook.

Die Seite fragt alle 30 Sekunden neu, alle 3 Sekunden, solange eine Verbindung auf ihre erste
Prüfung wartet. Die Übersicht zeigt, sobald es Verbindungen gibt, eine Zeile mit Name, Version
und Stand je Dienst; die Systemseite eine Liste mit letzter Prüfung und letztem Fehler.

## Für andere Bereiche (Abgleich, Hermes, Benachrichtigungen)

Außerhalb von `integrations/` baut nur `filmarr/connections.py` Adapter. Alle anderen fangen
dort an:

```python
from filmarr.connections import NoConnectionError, get_connections
from filmarr.core.connections.hooks import IncomingWebhook
from filmarr.integrations.base import ServiceKind

connections = get_connections(context)      # AppContext; je Anwendung eine Instanz

# Die Verbindung einer Art, ohne etwas zu bauen. None: keine da oder abgeschaltet.
config = await connections.config(ServiceKind.SEERR)
config = await connections.require(ServiceKind.SEERR)       # wirft NoConnectionError
config = await connections.config_by_id(connection_id)      # für Verweise aus Tabellen

# Adapter bauen und wieder schließen, mit dem Typ der Rolle:
async with connections.radarr() as radarr:          # MovieManager
    movies = await radarr.movies()
# ebenso sonarr() SeriesManager, seerr() RequestPortal, jellyfin() MediaServer,
# bazarr() SubtitleManager, sabnzbd() UsenetClient, qbittorrent() DownloadClient,
# prowlarr() IndexerManager; allgemein open(kind) -> ServiceAdapter.
# Alle werfen NoConnectionError, wenn es keine eingeschaltete Verbindung der Art gibt.

# Aus einer ConnectionConfig selbst bauen (dann selbst schließen, am besten mit async with):
async with connections.build(config) as adapter: ...

# Eingehende Webhooks hören (zum Beispiel in register() eines Job-Moduls):
async def on_radarr(message: IncomingWebhook) -> None:
    ...                                    # schnell: am besten nur einen Job einreihen

unsubscribe = connections.webhooks.subscribe(on_radarr, ServiceKind.RADARR)
```

- `IncomingWebhook` hat `connection_id`, `kind`, `received_at` und `event`, die gelesene
  Nachricht: `managers.base.WebhookEvent` (Radarr, Sonarr), `portal.base.WebhookEvent` (Seerr),
  `mediaserver.base.MediaServerEvent` (Jellyfin). Typ `WebhookPayload` in
  `core/connections/hooks.py`.
- Ohne Art bei `subscribe` hört ein Empfänger alle Arten. Ein Empfänger, der wirft, wird
  geloggt und hält die anderen nicht auf. Empfänger laufen, während der Dienst auf die Antwort
  wartet: nur festhalten, was zu tun ist, die Arbeit macht ein Job.
- `UnreadableCredentialsError` (aus `core/connections/store.py`) kommt aus `config`, `require`
  und den Öffnern, wenn gespeicherte Zugangsdaten nicht zum Schlüssel passen.
- **Tests:** `get_connections(app.state.context).use_transport(ServiceKind.SEERR,
  httpx.MockTransport(...))` lässt Adapter dieser Art mit einem nachgebauten Dienst sprechen
  (`FakeSeerr`, `FakeJellyfin` aus den Tests der Adapter). Eine Verbindung legt ein Test über
  `POST /api/v1/connections` oder `core.connections.store.create_connection` an.

## Von Claude gewählt

Nicht vorgegeben, bei Bedarf änderbar:

- Prüfung alle 2 Minuten, bei Ausfall 2, 4, 8, 16, dann 30 Minuten, bei „Zugang abgelehnt“
  30 Minuten; Zeitlimit 60 Sekunden je Prüfung, 90 Sekunden fürs Eintragen eines Webhooks.
- `ServiceStatus.auth_failed` in allen Adaptern, statt „Zugang abgelehnt“ aus dem Text zu raten.
- Webhook-Geheimnis je Verbindung, als Bearer oder als Passwort von HTTP Basic; jede Ablehnung
  gleich (401). Kein Verlaufseintrag je Webhook; eine abgeschaltete Verbindung nimmt Webhooks
  an, gibt sie aber nicht weiter.
- „In Radarr / Sonarr eintragen“ ersetzt einen früheren Eintrag „Filmarr“ oder einen mit
  derselben Adresse; Seerrs einzigen Webhook ersetzt es nur nach Rückfrage.
- Löschen erst nach dem Abschalten; der Name einer Verbindung ist leer der Name des Dienstes.
- Die Texte, wofür Filmarr einen Dienst braucht und wo der API-Key steht, stehen in der
  Oberfläche (`connections.de.ts`), nicht im Katalog des Backends.

## Für den Probebetrieb offen

- Alles hier lief nur gegen nachgebaute Dienste. Zu prüfen: Erkennt die Überwachung bei jedem
  echten Dienst „nicht erreichbar“ und „Zugang abgelehnt“ richtig, und ist die Version auf der
  Karte die, die der Dienst in seiner Oberfläche zeigt?
- Schicken Radarr und Sonarr das Passwort per HTTP Basic auch beim Test-Ereignis, und kommt
  der Webhook über den Reverse Proxy vor Filmarr (`requests.example.com`) mit der Kopfzeile
  `Authorization` an? Manche Proxys oder eine vorgeschaltete Anmeldung entfernen sie.
- Schickt das Webhook-Plugin von Jellyfin die Kopfzeile der „Generic Destination“ mit?
- Klappt „In Radarr / Sonarr / Seerr eintragen“ mit echten Diensten, und welche Adresse von
  Filmarr erreichen die Dienste auf YAMS (Name des Containers oder `requests.example.com`)?
- Stimmen die Wege zum API-Key in den Texten mit den Oberflächen der Dienste auf `latest`?
- Wie oft Jellyfin Wiedergaben meldet, und ob das Schreiben von `last_webhook_at` bei vielen
  Meldungen stört.
- qBittorrent sperrt eine Adresse nach mehreren falschen Anmeldungen. Die Überwachung fragt bei
  `auth_failed` nur alle 30 Minuten; ob das unter der Sperrgrenze bleibt, zeigt der Betrieb.
