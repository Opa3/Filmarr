# Seerr

Der Adapter für Seerr liest die Anfragen, die Menschen dort stellen, und handelt dort im Auftrag
von Filmarr: anfragen, freigeben, ablehnen, erneut versuchen, löschen. Die Suche nach Filmen und
Serien läuft über Seerr, ebenso die gemeldeten Probleme. Über den Webhook von Seerr erfährt
Filmarr, wenn sich etwas tut. Seerr bleibt das Request-Portal; der Adapter speichert nichts und
hat keine eigene Oberfläche.

Code: `backend/src/filmarr/integrations/portal/`

| Datei      | Inhalt                                                                                      |
| ---------- | ------------------------------------------------------------------------------------------- |
| `base.py`  | Die Schnittstelle `RequestPortal` und alle Datentypen. Nur diese Datei darf der Rest von Filmarr importieren. |
| `seerr.py` | Der Adapter für Seerr und Jellyseerr.                                                       |

Gebaut gegen den Quelltext und die OpenAPI-Beschreibung von Seerr 3.0 bis 3.5.2 und
Jellyseerr 2.0 bis 2.7.3 (alle unter `/api/v1`, Schlüssel im Header `X-Api-Key`). Ziel ist die
aktuelle stabile Version von Seerr; Filmarr rechnet mit genau einer Instanz.
Jellyseerr ist nicht das Ziel. Was der Adapter dafür schon
kann, bleibt, die Unterschiede stehen [unten](#unterschiede-der-versionen).

## Benutzen

Einen Adapter baut immer die Registry, nie ein Modul selbst:

```python
from filmarr.integrations.portal.base import RequestFilter, RequestPortal
from filmarr.integrations.registry import build_adapter

async with build_adapter(config) as adapter:      # config: ConnectionConfig der Art seerr
    seerr: RequestPortal = adapter
    status = await seerr.status()                 # wirft nie
    waiting = await seerr.list_requests(only=RequestFilter.PENDING)
```

`status()` fragt zuerst `/status` (die Version, antwortet jedem) und dann `/settings/main`.
Erst die zweite Antwort beweist, dass der API-Key gilt, und sie liefert den Namen der Instanz.
Ein falscher Schlüssel ergibt `ok=False` mit Version und der Meldung „the API key is not
accepted“. Alle anderen Methoden werfen die Fehler aus `integrations/base.py` und die beiden
aus `portal/base.py` ([Fehler](#fehler)).

## Was der Adapter kann

| Bereich            | Methoden                                                                    |
| ------------------ | --------------------------------------------------------------------------- |
| Anfragen lesen     | `list_requests` (seitenweise, nach Stand, Art und Person, sortiert), `get_request`, `count_requests` |
| Anfragen ändern    | `create_request`, `approve_request`, `decline_request`, `retry_request`, `delete_request` |
| Suche und Details  | `search`, `get_movie`, `get_series`                                         |
| Personen, Server   | `list_users`, `get_user`, `list_servers`                                    |
| Gemeldete Probleme | `list_issues`, `get_issue`, `comment_issue`, `resolve_issue`, `reopen_issue` |
| Webhook            | `webhook_template`, `parse_webhook`, `get_webhook`, `install_webhook`, `remove_webhook` |

Die ändernden Methoden nehmen `acting_user_id`. Dann handelt Filmarr als diese Person von
Seerr (Kopfzeile `X-API-User`): Seerr prüft ihre Rechte und schreibt ihren Namen an die
Änderung. Ohne `acting_user_id` handelt der Besitzer des API-Keys, in Seerr der erste Admin.
Gelesen wird immer mit dem Schlüssel allein.

## Datentypen

- Ein Titel ist `(kind, tmdb_id)` mit `kind` = `movie` oder `series`. `PortalMedia` ist, was
  Seerr über einen Titel weiß. Das gibt es nur, wenn jemand den Titel angefragt hat oder Seerr
  ihn in der Bibliothek gefunden hat. Es trägt den Stand in normaler Qualität (`standard`) und
  in 4K (`four_k`), jeweils mit dem Radarr- oder Sonarr-Server, an den Seerr den Titel gegeben
  hat (`server_id`), der Nummer des Titels dort (`server_item_id`) und der Kennung in Jellyfin
  (`jellyfin_media_id`).
- `MediaRequest`: Kennung, Art, Stand, 4K, Titel (`media`), angefragte Staffeln mit ihrem Stand,
  `requested_by`, `decided_by`, `created_at`, `updated_at`, gewünschter Server, Profil, Ordner
  und Tags. `request.state` ist der Stand des Titels in der Qualität der Anfrage,
  `request.tmdb_id` und `request.tvdb_id` die Kennungen des Titels.
- Kennungen von Jellyfin (Titel und Konten) sind immer 32 Hexziffern, klein, ohne Bindestriche.
- Zeiten sind `datetime` in UTC, Laufzeiten `timedelta`. Die Typen sind unveränderlich und
  enthalten kein rohes JSON.
- Poster kommen als volle Adresse bei TMDB
  (`https://image.tmdb.org/t/p/w600_and_h900_bestv2/…`), so wie Seerr sie selbst in seinen
  Benachrichtigungen benutzt. Zwischenspeichern macht der Kern.
- Listen kommen als `Page[T]` mit `items`, `total`, `page` (ab 1), `pages`, `page_size` und
  `has_more`.

Die Stände tragen die Wörter von Seerr:

| `RequestStatus` | Nummer in Seerr | Bedeutung                                                     |
| --------------- | --------------- | ------------------------------------------------------------- |
| `pending`       | 1               | wartet auf eine Entscheidung                                  |
| `approved`      | 2               | freigegeben und an Radarr oder Sonarr gegeben, noch nicht da  |
| `declined`      | 3               | abgelehnt                                                     |
| `failed`        | 4               | die Übergabe an Radarr oder Sonarr ging schief; erneut versuchen |
| `completed`     | 5               | alles da, was angefragt war (erst ab Jellyseerr 2.6)          |

| `MediaStatus`         | Nummer in Seerr | Bedeutung                                              |
| --------------------- | --------------- | ------------------------------------------------------ |
| `unknown`             | 1               | Seerr kennt den Titel, angefragt oder da ist nichts    |
| `pending`             | 2               | angefragt, wartet auf eine Entscheidung                |
| `processing`          | 3               | freigegeben und unterwegs                              |
| `partially_available` | 4               | teilweise da (Serien)                                  |
| `available`           | 5               | da                                                     |
| `blocklisted`         | 6               | gesperrt, niemand darf ihn anfragen (Jellyseerr 2: „blacklisted“) |
| `deleted`             | 7               | war da und ist wieder weg (erst ab Jellyseerr 2.6)     |

`MediaStatus.in_library` heißt „mindestens teilweise da“, `MediaStatus.requested` heißt
„angefragt und noch nicht da“. Eine Nummer, die der Adapter nicht kennt, wird `unknown` und
einmal im Log gemeldet.

## Anfragen im Namen einer Person

`create_request(NewRequest(...))` mit `kind`, `tmdb_id`, `seasons` (für Serien: `None` für alle
oder die Nummern), `is_4k`, `user_id`, `approve` und den Wünschen `server_id`, `profile_id`,
`root_folder`, `language_profile_id`, `tags`.

| `user_id` | `approve` | Was Seerr tut                                                              |
| --------- | --------- | -------------------------------------------------------------------------- |
| leer      | egal      | Der Besitzer des API-Keys fragt für sich an. Die Anfrage ist sofort freigegeben. |
| Person    | `False`   | Als hätte die Person selbst angefragt (Kopfzeile `X-API-User`): Ihre Rechte, ihr Kontingent und ihre automatische Freigabe zählen. |
| Person    | `True`    | Der Besitzer fragt für die Person an (`userId` im Body): Sie steht als Anfragende da, die Anfrage ist sofort freigegeben. Ihr Kontingent zählt trotzdem. |

Anfragen aus Hermes laufen unter einem festen Seerr-Konto
und brauchen keine Freigabe. Mit `NewRequest(..., user_id=<festes Konto>, approve=True)`
ist die Anfrage sofort freigegeben. Fragt Filmarr als das Konto selbst an (`approve=False`) und
lässt Seerr die Anfrage warten, weil dem Konto die automatische Freigabe fehlt, gibt
`approve_request` sie gleich frei: `create_request` gibt die neue Anfrage mit ihrem Stand
zurück.

Wünsche für Server, Profil und Ordner prüft der Adapter, bevor er anfragt: Der Server muss in
Seerr für diese Art und Qualität existieren, und wer als Person anfragt, muss wählen dürfen
(Admin, „Manage Requests“ oder „Advanced Requests“). Sonst lehnt er mit `unknown_server`
beziehungsweise `no_permission` ab. Der Grund: Seerr 3.5 lässt Wünsche einer Person ohne dieses
Recht stillschweigend fallen, ab 3.5.2 nimmt es für einen unbekannten Server ebenso still den
Standard-Server, und ältere Versionen übernehmen alles ungeprüft.

Staffeln, die schon angefragt oder da sind, fragt Seerr nicht noch einmal an. Bleibt nichts
übrig, antwortet es mit HTTP 202, und der Adapter meldet `nothing_to_request`. Nach dem Anlegen
liest der Adapter die Anfrage neu: Ob sie wartet oder schon freigegeben ist, steht in ihrem
Stand.

## Entscheiden, erneut versuchen, löschen

- `approve_request` und `decline_request` gehen nur bei wartenden Anfragen, `retry_request`
  nur bei fehlgeschlagenen. Seerr prüft das selbst erst ab 3.5.0, ältere Versionen ändern jede
  Anfrage. Der Adapter liest die Anfrage deshalb vorher und hält alle Versionen an die Regel
  (`wrong_state`).
- `delete_request` entfernt nur die Anfrage aus Seerr. Filme, Serien und Dateien in Radarr und
  Sonarr bleiben, wo sie sind.
- Nach jeder Änderung liest der Adapter die Anfrage neu und gibt sie zurück, denn die Antworten
  der Änderungen sehen je nach Version verschieden aus.

## Fehler

| Fehler                          | Wann                                                                 |
| ------------------------------- | -------------------------------------------------------------------- |
| `PortalRefusedError`            | Seerr sagt aus einem Grund nein. `reason` ist einer von `no_permission`, `quota_exceeded`, `blocklisted`, `already_requested`, `nothing_to_request`, `wrong_state`, `unknown_server`, `webhook_in_use`, `other`; `detail` ist Seerrs eigener Satz. Erneut versuchen hilft nicht. |
| `PortalNotFoundError`           | Die Anfrage, die Person oder das Problem, das geändert werden soll, gibt es nicht (mehr). Wer etwas Einzelnes liest (`get_request`, `get_user`, `get_issue`), bekommt stattdessen `None`. |
| `IntegrationAuthError`          | Der API-Key gilt nicht, oder der CSRF-Schutz von Seerr ist an.       |
| `IntegrationUnavailableError`   | Nicht erreichbar, Zeitüberschreitung, Fehler im Server (5xx). Seerrs Satz steht dabei, zum Beispiel ein Fehler von TMDB oder Radarr. |
| `IntegrationRateLimitError`     | HTTP 429.                                                            |
| `IntegrationResponseError`      | Eine Antwort, die nicht nach Seerr aussieht, eine Umleitung (Anmeldeseite davor?), oder Seerr lehnt die Form des Aufrufs ab (HTTP 400). |

Seerr benutzt denselben HTTP-Status für Verschiedenes, der Adapter liest deshalb Seerrs Satz
aus dem Body mit. HTTP 403 kann heißen: falscher Schlüssel, unbekannte Person in
`X-API-User`, fehlendes Recht, Kontingent erschöpft oder Titel gesperrt. Ohne Satz (der Wächter
vor der API) fragt der Adapter die Person mit dem Schlüssel allein ab und unterscheidet so
„Person gibt es nicht“, „Person darf das nicht“ und „Schlüssel falsch“. Ein fehlendes Problem
meldet Seerr mit HTTP 500 („Issue not found.“), eine unbekannte Person beim Anfragen mit HTTP
500 und dem Satz seiner Datenbank. Beides wird `PortalNotFoundError`.

Seerrs Satz kommt in eine Zeile, wird auf 200 Zeichen gekürzt, Adressen werden zu `[address]`,
bekannte Zugangsdaten zu `***`. Fehlermeldungen nennen den Namen der Verbindung, nie die
Adresse. Eine Antwort, die der Adapter nicht versteht, landet nie im Log, nur die Stelle, an
der sie bricht.

## Suche und Details

- `search(text, language="de", page=1)` findet Filme und Serien. Personen und Sammlungen, die
  Seerr auch findet, fallen weg, zählen aber in `total`. Eine Seite hat immer 20 Einträge (so
  liefert TMDB). Der Text geht vollständig prozentkodiert hinaus (Leerzeichen als `%20`, nie
  `+`), weil Seerr sonst mit HTTP 400 ablehnt. `tmdb:123`, `tvdb:123`, `imdb:tt…` und
  `year:2021` sind in Seerr besondere Suchen nach einer Kennung.
- Ein Treffer (`SearchResult`) hat `kind`, `tmdb_id`, `title`, `original_title`, `year`,
  `release_date`, `overview`, `poster_url`, `original_language` und `media` (`None`: weder
  angefragt noch da). `hit.status()` und `hit.status(is_4k=True)` sagen, ob er da oder
  angefragt ist.
- `get_movie(tmdb_id, language=...)` und `get_series(...)` liefern die Kennungen bei TMDB, TVDB
  und IMDb, Titel, Originaltitel, Jahr, Kurztext, Poster, Genres, Laufzeit (bei Serien einer
  üblichen Folge), den Stand bei TMDB (`release_status`, etwa „Released“ oder „Returning
  Series“), `media` und alle Anfragen für den Titel. Serien haben dazu ihre Staffeln mit
  Folgenzahl, erster Ausstrahlung und Stand in Seerr (Staffel 0 sind die Extras) sowie die Zahl
  der Staffeln und Folgen.
- Die Sprache ist `de` oder `en`, Seerr nimmt jede, die TMDB kennt.

## Personen und Server

- `PortalUser`: `id`, `display_name` (so wie Seerr ihn bildet), `email`, `jellyfin_username`,
  `jellyfin_user_id`, `is_admin`, `can_request`, `auto_approve`, `request_count`, `created_at`.
  Die drei Rechte sind grob und gelten für die normale Qualität. Ob eine Anfrage wirklich ohne
  Freigabe durchgeht, entscheidet Seerr je Anfrage; maßgeblich ist der Stand der neuen Anfrage.
- `list_servers()` liefert die Radarr- und Sonarr-Server aus Seerrs Einstellungen: `id` (nur je
  Art eindeutig, Radarr 0 und Sonarr 0 sind zwei Server), Name, 4K, Standard, Adresse,
  Standard-Profil, Standard-Ordner und `api_key_fingerprint`. Über den Fingerabdruck (SHA-256 des
  Schlüssels, `api_key_fingerprint()` in `base.py`) findet der Kern die passende Verbindung von
  Filmarr, auch wenn Seerr den Dienst unter einer anderen Adresse erreicht. Der Schlüssel selbst
  verlässt den Adapter nie und ist fürs Log gesperrt.

## Gemeldete Probleme

`list_issues(only=...)` liest offene, gelöste oder alle Probleme. Seerr zeigt ohne Filter nur
die offenen, der Adapter nennt den Filter deshalb immer. `get_issue` liefert ein Problem mit
dem ganzen Gespräch, `comment_issue`, `resolve_issue` und `reopen_issue` ändern es.

- Ein Problem gilt für eine Staffel und Folge (`season`, `episode`) oder für den ganzen Titel
  (`None`). Art ist `video`, `audio`, `subtitles` oder `other`.
- Die erste Bemerkung ist die Meldung selbst. Vollständig mit Verfassern sind die Bemerkungen
  nur aus `get_issue`: In Listen schickt Jellyseerr 2 keine und Seerr 3 keine Verfasser.
- Nach der meldenden Person filtern kann Seerr nicht (der Parameter heißt in der
  API-Beschreibung anders als im Code). Der Adapter bietet es deshalb nicht an.

## Webhook

Seerr hat genau einen Webhook. Filmarr trägt dort eine eigene JSON-Vorlage ein und liest mit
`parse_webhook` genau diese.

- **Vorlage** (`webhook_template()`): Sie trägt die Marke `"filmarr": 1` (Version der Vorlage)
  und die Bereiche `media`, `request`, `issue`, `comment` und `extra`. Sie enthält nur Namen,
  keine Mailadressen und keine Bilder von Personen.
- **Ereignisse** (Bitmaske 4062): Anfrage wartet, freigegeben, automatisch freigegeben,
  abgelehnt, da, fehlgeschlagen; Problem gemeldet, kommentiert, gelöst, wieder geöffnet. Die
  Testnachricht kommt trotzdem, wenn jemand in Seerr auf „Test“ drückt. Automatische Anfragen
  aus Watchlists schickt Seerr nie an den Webhook.
- **Eintragen** (`install_webhook(url, authorization=..., replace=False)`): setzt Adresse,
  Vorlage, Ereignisse und die Kopfzeile `Authorization`, die Seerr bei jeder Nachricht
  mitschickt. Eigene Kopfzeilen und Variablen in der Adresse aus einer früheren Verwendung
  werden geleert. Zeigt der Webhook schon woandershin (auch wenn er aus ist), lehnt der Adapter
  mit `webhook_in_use` ab, außer mit `replace=True`. Die Meldung nennt dabei nur den Host,
  nicht die ganze Adresse, weil darin ein Token stehen kann.
- **Prüfen** (`get_webhook(url, authorization=...)`) gibt einen `WebhookState`: eingeschaltet,
  zeigt hierher (sonst `other_target` mit dem Host), Vorlage aktuell, alle Ereignisse an,
  Kopfzeile stimmt; `installed` heißt alles zusammen.
- **Entfernen** (`remove_webhook(url)`) schaltet den Webhook aus und leert Adresse und
  Kopfzeile, aber nur, wenn er auf `url` zeigt.
- **Lesen** (`parse_webhook(body)`) gibt ein `WebhookEvent`: Art (`WebhookEventType`, Seerrs
  Wörter klein geschrieben, etwa `media_pending`), Betreff („Dune (2021)“), Text, Art des
  Titels, TMDB-, TVDB- und IMDb-Kennung, Stand normal und in 4K, Kennung in Jellyfin, Nummer
  der Anfrage und Name der anfragenden Person, angefragte Staffeln, Nummer, Art, Stand, Staffel
  und Folge eines Problems, wer es gemeldet hat, eine Bemerkung und wer sie schrieb. Seerr
  schickt alle Werte als Text; leere und nicht ersetzte `{{…}}` werden `None`. Eine Nachricht,
  die nicht mit der Vorlage gemacht ist, wird mit `IntegrationResponseError` abgelehnt.
- Seerr schickt keine Kennungen von Personen, nur Namen, und je älter, desto weniger. Wer mehr
  braucht, liest die Anfrage oder das Problem mit seiner Nummer neu.
- Filmarr nimmt die Nachrichten unter `<Adresse von Filmarr>/api/hooks/seerr` an
  ([verbindungen.md](verbindungen.md#webhooks)): Die Route prüft die Kopfzeile `Authorization`
  (`Bearer <Geheimnis der Verbindung>`, als `authorization` an `install_webhook` übergeben) und
  gibt den Body an `parse_webhook`. Eine Nachricht, die nicht mit der Vorlage gemacht ist,
  beantwortet sie mit 400.

Die Vorlage speichern die Versionen verschieden: Bis Seerr 3.2 (und in Jellyseerr 2) muss der
Client den Text der Vorlage noch einmal als JSON verpacken, ab 3.3 verpackt der Server selbst.
Falsch verpackt speichert Seerr etwas, das es nicht senden kann. Der Adapter wählt die Form
nach der Version, liest das Ergebnis zurück und schreibt die andere Form, wenn Seerr die
Vorlage nicht als Text zeigt. Erst wenn Seerr genau Filmarrs Vorlage zeigt, gilt sie als
eingetragen.

## Unterschiede der Versionen

| Was                                                         | Jellyseerr 2.x                       | Seerr 3.x                                       |
| ----------------------------------------------------------- | ------------------------------------ | ----------------------------------------------- |
| Stände `completed` und `deleted`, Filter `completed`, `deleted` und `mediaType` der Anfrageliste | ab 2.6                               | ja                                              |
| Zähler `completed` in `/request/count`                      | fehlt, der Adapter fragt die Liste   | ja                                              |
| Nur wartende freigeben oder ablehnen, nur fehlgeschlagene wiederholen | prüft Seerr nicht, der Adapter schon | ab 3.5.0                                        |
| Wünsche für Server, Profil und Ordner ohne das Recht dazu   | übernommen                           | ab 3.5.0 still verworfen (der Adapter prüft vorher) |
| Unbekannter Server                                          | übernommen                           | ab 3.5.2 still der Standard-Server (der Adapter prüft vorher) |
| Vorlage des Webhooks                                        | Client verpackt doppelt              | ab 3.3 verpackt der Server                      |
| Webhook-Variablen IMDb und Jellyfin-Kennung                 | fehlen                               | ab 3.2                                          |
| Bemerkungen in der Liste der Probleme                       | keine                                | ohne Verfasser                                  |
| Gesperrte Titel heißen                                      | blacklisted                          | blocklisted                                     |

## Grenzen von Seerr

- Seerr zählt keine fehlgeschlagenen Anfragen. `count_requests` fragt dafür die Liste mit dem
  Filter `failed` (ein Aufruf mehr).
- Für jede Seite der Anfrageliste fragt Seerr bei allen Radarr- und Sonarr-Servern die Profile
  ab. Lieber größere Seiten seltener abrufen.
- Anfragen und Probleme tragen keine Titel, nur Kennungen. Die Namen kommen aus `get_movie` und
  `get_series`; zwischenspeichern ist Sache des Kerns.
- Seerr kennt keinen Zeitpunkt der Entscheidung, nur `updated_at` der Anfrage.
- Die Suche antwortet bei einem Fehler von TMDB mit einer leeren Liste. Kein Treffer beweist
  also nicht, dass es den Titel nicht gibt.
- Details zu einer Kennung, die TMDB nicht kennt, antworten mit HTTP 500, genau wie ein Ausfall
  von TMDB.
- Ist in Seerr der CSRF-Schutz an (Einstellungen, Netzwerk), lehnt Seerr jede Änderung von
  außen ab. Für Filmarr muss er aus bleiben.

## Tests

`backend/tests/integrations/portal/`: `FakeSeerr` in `fake_seerr.py` spielt Seerr hinter
`httpx.MockTransport`, samt dem Wächter vor der API (Schlüssel, `X-API-User`), der Prüfung der
Abfragen wie Seerrs Validator (reservierte Zeichen, unbekannte Parameter), dem Speichern der
Webhook-Einstellungen in beiden Arten und dem Füllen der Vorlage wie Seerrs Webhook. Die
Antworten liegen als JSON unter `fixtures/`; Namen, Adressen, Schlüssel und Konten darin sind
erfunden.

## Für den Probebetrieb offen

Der Adapter ist gegen den Quelltext und die API-Beschreibung von Seerr gebaut, lief aber noch
nie gegen ein echtes Seerr. Beim Probebetrieb zu prüfen:

- Erkennt `status()` ein echtes Seerr mit Version und Namen?
- Stimmen die Antworten zu Anfragen, Details, Personen und Problemen mit den Testdaten überein,
  vor allem `profileName`, die 4K-Felder und `jellyfinMediaId`?
- Trägt `install_webhook` die Vorlage in der eingesetzten Version beim ersten Schreiben richtig
  ein? Danach in Seerr auf „Test“ drücken und prüfen, dass der Body mit `parse_webhook` lesbar
  ist und die Kopfzeile `Authorization` ankommt.
- Nimmt Seerr Anfragen mit `X-API-User` im Namen einer Person an, und greift deren automatische
  Freigabe wie erwartet?
- Wie verhält sich das feste Konto für Hermes: sofort freigegeben, zählt ein Kontingent?
- Ist der CSRF-Schutz in Seerr aus?
- Wie lange brauchen Anfrageliste und Zähler mit einem echten Bestand?
- Liefert die Suche auf Deutsch die erwarteten Titel und Poster?
