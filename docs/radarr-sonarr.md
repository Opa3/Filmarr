# Radarr und Sonarr

Die Adapter für Radarr und Sonarr lesen, was die beiden Dienste über Filme, Serien, Downloads
und Verlauf wissen, und lösen dort Aktionen aus: suchen, einen Treffer laden, einen hängenden
Download importieren oder entfernen, einen Titel hinzufügen oder entfernen. Dazu lesen sie, was
die Dienste per Webhook melden. Sie speichern nichts und haben keine eigene Oberfläche.
Was mit den Daten geschieht (Abgleich, Spur eines Titels, Diagnose), entscheidet der Kern.

Code: `backend/src/filmarr/integrations/managers/`

| Datei       | Inhalt                                                                       |
| ----------- | ---------------------------------------------------------------------------- |
| `base.py`   | Die Schnittstellen `MediaManager`, `MovieManager`, `SeriesManager` und alle Datentypen. Nur diese Datei darf der Rest von Filmarr importieren. |
| `arr.py`    | Was beide Dienste gleich machen: HTTP, Queue, Verlauf, Kommandos, Treffer, manueller Import, Sperrliste, Angaben zur Instanz. |
| `radarr.py` | Filme und die Wörter, die nur Radarr benutzt.                                |
| `sonarr.py` | Serien, Staffeln, Episoden und die Wörter, die nur Sonarr benutzt.           |

Gebaut gegen die API-Beschreibungen von Radarr 5/6 und Sonarr 4 (beide `/api/v3`, Schlüssel im
Header `X-Api-Key`).

## Benutzen

Einen Adapter baut immer die Registry, nie ein Modul selbst:

```python
from filmarr.integrations.managers.base import MovieManager, collect_pages
from filmarr.integrations.registry import build_adapter

async with build_adapter(config) as adapter:      # config: ConnectionConfig der Art radarr
    radarr: MovieManager = adapter
    status = await radarr.status()                # wirft nie, auch wenn Radarr nicht antwortet
    queue = await collect_pages(lambda page: radarr.queue(page=page))
```

`status()` meldet auch, wenn unter der Adresse ein anderer Dienst antwortet (Sonarr statt
Radarr) oder die Adresse auf eine Anmeldeseite umleitet. Alle anderen Methoden werfen die
Fehler aus `integrations/base.py`.

## Was die Adapter können

Beide Dienste (`MediaManager`):

| Bereich          | Methoden                                                                 |
| ---------------- | ------------------------------------------------------------------------ |
| Instanz          | `status`, `health`, `disk_space`, `root_folders`, `quality_profiles`, `tags`, `download_clients` |
| Queue            | `queue` (seitenweise), `remove_from_queue`                               |
| Verlauf          | `history` (seitenweise, nach Ereignis und `download_id`), `history_since`, `mark_failed` |
| Suche            | `search_missing`, `search_cutoff_unmet`, `refresh_downloads`, `command` (Stand eines Kommandos) |
| Treffer          | `releases` (interaktive Suche), `grab`                                   |
| Manueller Import | `import_candidates`, `manual_import`                                     |
| Sperrliste       | `blocklist`, `remove_from_blocklist`                                     |
| Webhooks         | `parse_webhook`, `webhooks`, `create_webhook`, `delete_webhook`          |
| Profile und Formate | `languages`, `quality_options`, `custom_formats`, `save_custom_format`, `delete_custom_format`, `save_quality_profile` |

Nur Radarr (`MovieManager`): `movies`, `movie`, `movie_by_tmdb`, `history_for_movie`,
`missing`, `cutoff_unmet`, `calendar`, `search_movies`, `lookup`, `add_movie`, `set_monitored`,
`set_quality_profile`, `delete_movie`, `delete_movie_file`.

Nur Sonarr (`SeriesManager`): `all_series`, `series`, `series_by_tvdb`, `episodes`,
`history_for_series`, `missing`, `cutoff_unmet`, `calendar`, `search_series`, `search_season`,
`search_episodes`, `lookup`, `add_series`, `set_monitored`, `set_season_monitored`,
`set_quality_profile`, `delete_series`.

## Regeln der Datentypen

- Zeiten sind `datetime` in UTC, Größen Bytes, Dauern `timedelta`, Anteile 0.0 bis 1.0.
- Zustände sind `StrEnum` mit den Wörtern des Dienstes (`importBlocked`, `downloadFailed`).
- `download_id` ist genau die `downloadId` von Radarr und Sonarr: bei qBittorrent der
  Info-Hash, bei SABnzbd die `nzo_id`. Über sie findet der Kern denselben Download im
  Download-Client wieder. Groß- und Kleinschreibung beim Vergleich nicht beachten.
- Die Typen sind unveränderlich und enthalten kein rohes JSON.
- Fehlt in einer Antwort ein Feld oder hat es den falschen Typ, gilt es als „nicht vorhanden“.
  Nur die Nummer eines Eintrags ist Pflicht; fehlt sie, ist die Antwort ein Fehler
  („unexpected answer“).

## Queue: warum etwas hängt

Ein `QueueItem` trägt drei Angaben zum Zustand:

| Feld             | Bedeutung                                                                |
| ---------------- | ------------------------------------------------------------------------ |
| `status`         | Was der Download-Client meldet: `downloading`, `completed`, `paused`, `delay`, `failed`, … |
| `tracked_state`  | Wo der Dienst mit dem Download steht: `downloading`, `importPending`, `importBlocked`, `importing`, `imported`, `failedPending`, `failed`, `ignored` |
| `tracked_status` | Die Bewertung dazu: `ok`, `warning`, `error`                             |

Der Grund steht in `status_messages` (Titel und Zeilen, zum Beispiel „Not an upgrade for
existing movie file(s)“) und in `error_message`. `importBlocked` heißt: Der Download ist
fertig, aber Radarr oder Sonarr importiert ihn nicht von selbst. Dann hilft der manuelle
Import oder das Entfernen.

Ein Eintrag ohne `download_id` ist noch nicht beim Download-Client (Status `delay`). Ein
Eintrag ohne `movie_id` beziehungsweise `series_id` ist ein Download, den der Dienst keinem
Titel zuordnen kann.

**Sonarr führt einen Download je Episode einmal.** Ein Staffelpaket mit acht Episoden sind acht
Einträge mit derselben `download_id`, in der Queue wie im Verlauf. Die Episode hängt an jedem
Eintrag (`episode`), die Serie nicht: Sie steht über `series_id` in `all_series()`.

## Eingreifen

- **`remove_from_queue(queue_id, remove_from_client=…, blocklist=…, skip_redownload=…)`**: Die
  drei Schalter haben mit Absicht keine Vorgabe. Radarr und Sonarr löschen den Download im
  Client, wenn man den Schalter weglässt; der Adapter schickt deshalb immer alle mit.
  `blocklist=True` sperrt das Release, `skip_redownload=True` verhindert, dass der Dienst
  sofort einen Ersatz sucht.
- **`grab(guid, indexer_id, …)`** lädt einen Treffer der interaktiven Suche, auch einen
  abgelehnten. Die Dienste merken sich Treffer nur 30 Minuten; danach antwortet `grab` mit
  „try searching again“, und die Suche muss neu laufen. Bei einem Treffer ohne Zuordnung
  (`movie_id` oder `series_id` leer) gibt man den Titel mit: `movie_id=` bei Radarr,
  `episode_id=` oder `series_id=` bei Sonarr.
- **`manual_import(files)`**: `import_candidates(download_id)` liefert die Dateien eines
  Downloads mit dem, was der Dienst erkannt hat, und den Gründen, warum er nicht importiert.
  `candidate.choose()` übernimmt die erkannte Zuordnung, `candidate.choose(movie_id=15)`
  ändert sie. Der Import läuft als Kommando; `command(id)` zeigt, wie es ausging.
- **Suchen** (`search_movies`, `search_episodes`, …) starten ebenfalls ein Kommando und kehren
  sofort zurück. Ob etwas gefunden wurde, zeigen danach Queue und Verlauf.
- **`mark_failed(grab_id)`** („Als fehlgeschlagen markieren“ im Verlauf) sperrt das Release eines
  früheren Downloads, auch wenn es längst importiert ist. Gemeint ist der Eintrag „geladen“
  (`grabbed`): Bei jedem anderen Eintrag antworten die Dienste auch mit 200, sperren aber
  nichts. Ist in den Einstellungen „Fehlgeschlagene erneut herunterladen“ an, sucht der Dienst
  danach von selbst; eine zweite gleiche Suche nimmt er nicht an.
- **`remove_from_blocklist(ids)`** antwortet auch für Nummern mit 200, die es nicht (mehr) gibt.
- **`refresh_downloads()`** (Kommando `RefreshMonitoredDownloads`, wie „Aktualisieren“ in der
  Queue) lässt den Dienst die Downloads in den Clients neu ansehen und Fertiges importieren,
  wenn nichts mehr im Weg steht. Die Eingriffe nutzen es für „Erneut versuchen“
  ([eingriffe.md](eingriffe.md)).

## Titel hinzufügen, ändern und entfernen

Anfragen laufen weiter über Seerr. Diese Methoden sind für Eingriffe gedacht, etwa aus Hermes.

- **`lookup(term)`** sucht nach einem Titel oder einer Nummer (`tmdb:900010`, `imdb:tt…` bei
  Radarr, `tvdb:420010` bei Sonarr). Ein Treffer mit `id` ist schon in der Bibliothek.
- **`add_movie(tmdb_id, quality_profile_id=…, root_folder_path=…)`** und
  **`add_series(tvdb_id, quality_profile_id=…, root_folder_path=…)`** legen einen Titel an.
  Titel, Jahr und Staffeln holen die Dienste selbst. Gesucht wird nur mit `search=True`. Bei
  Serien bestimmt `monitor` (`all`, `future`, `missing`, `firstSeason`, …), welche Episoden
  überwacht werden. Sonarr verlangt beim Anlegen einen Titel, der Adapter schlägt ihn deshalb
  vorher nach.
- **`set_monitored(ids, monitored=…)`** schaltet die Überwachung von Filmen oder Serien.
  Bei Serien behalten Staffeln und Episoden ihren eigenen Schalter.
  **`set_season_monitored(series_id, season_number, monitored=…)`** schaltet eine Staffel
  samt ihren Episoden.
- **`delete_movie(id, delete_files=…)`** und **`delete_series(id, delete_files=…)`** nehmen
  einen Titel aus der Bibliothek. `delete_files` hat mit Absicht keine Vorgabe: Mit `True`
  löscht der Dienst den Ordner des Titels von der Platte. `add_exclusion=True` verhindert, dass
  Listen den Titel wieder hinzufügen.

Der Adapter fragt nicht nach. Dass in Filmarr nur nach ausdrücklicher Bestätigung gelöscht
wird, stellt sicher, wer diese Methoden aufruft (Oberfläche, Hermes-Werkzeug).

## Profile und Formate schreiben

Für die Qualitätsregeln ([qualitaet.md](qualitaet.md)). Die Adapter wissen nichts von den Regeln,
sie schreiben, was sie als Entwurf bekommen, und schicken nichts, wenn der Dienst es schon so hat
(`Saved.changed` ist dann `False`).

- **`quality_options()`** liest aus `GET /api/v3/qualityprofile/schema`, welche Qualitäten der
  Dienst kennt (Quelle, Auflösung, Modifikator), **`languages()`** aus `GET /api/v3/language`.
- **`save_custom_format(draft)`** legt ein Format an oder ändert das mit demselben Namen
  (`POST` oder `PUT /api/v3/customformat`). Die Bedingungen sind Sprache, Größe und Art der
  Veröffentlichung (einzelne Folge, Staffelpaket) und Auflösung. **`delete_custom_format(id)`** löscht eins,
  **`custom_formats()`** listet sie.
- **`save_quality_profile(draft)`** schreibt ein Profil (`/api/v3/qualityprofile`): Stufen aus
  einer oder mehreren Qualitäten, das Ziel („Cutoff“), Mindest- und Zielpunktzahl, die Punkte je
  Format und die Sprache „Beliebig“. Qualitäten, die in keiner Stufe stehen, bleiben im Profil
  ausgeschaltet, und zwar unten in der Liste, oder ganz oben, wenn der Entwurf sie unter
  `above_quality_ids` nennt: Die Dienste ordnen eine Datei nach dem Platz ihrer Qualität in der
  Liste, auch wenn die Qualität nicht angehakt ist, und was oben steht, zählt als besser als alles
  Erlaubte. Jedes andere Format des Dienstes steht mit 0 Punkten drin. Verglichen wird, was für
  Filmarr zählt (Stufen, was oben steht, Ziel, Schalter, Punkte ungleich 0), nicht jedes Byte.
- **`set_quality_profile(ids, profile_id)`** legt Filme (`PUT /api/v3/movie/editor`) oder Serien
  (`PUT /api/v3/series/editor`) auf ein Profil. Der Adapter ändert nur das Profil.

## Webhooks

Radarr und Sonarr melden Ereignisse, indem sie eine Adresse aufrufen. `parse_webhook(payload)`
liest den Body eines solchen Aufrufs in ein `WebhookEvent`. Die Funktion braucht keine
Verbindung: Es gibt sie als Methode des Adapters und als Funktion der Module `radarr` und
`sonarr`. Ist der Body kein JSON-Objekt, wirft sie `ValueError`.

`WebhookEventKind` hat für beide Dienste dieselben Wörter:

| `WebhookEventKind`          | Radarr (`eventType`)        | Sonarr (`eventType`)              |
| --------------------------- | --------------------------- | --------------------------------- |
| `test`                      | `Test`                      | `Test`                            |
| `grab`                      | `Grab`                      | `Grab`                            |
| `import`                    | `Download`                  | `Download` (eine Datei)           |
| `importComplete`            | gibt es nicht               | `Download` (ganzer Download)      |
| `rename`                    | `Rename`                    | `Rename`                          |
| `titleAdded`                | `MovieAdded`                | `SeriesAdd`                       |
| `titleDeleted`              | `MovieDelete`               | `SeriesDelete`                    |
| `fileDeleted`               | `MovieFileDelete`           | `EpisodeFileDelete`               |
| `health`, `healthRestored`  | `Health`, `HealthRestored`  | `Health`, `HealthRestored`        |
| `applicationUpdate`         | `ApplicationUpdate`         | `ApplicationUpdate`               |
| `manualInteractionRequired` | `ManualInteractionRequired` | `ManualInteractionRequired`       |

Ein `WebhookEvent` nennt den Titel (`movie_id` oder `series_id`, `tmdb_id`, `tvdb_id`,
`imdb_id`, `title`, bei Sonarr die `episodes`), den Download (`download_id`,
`download_client`, `release_title`, `indexer`, `quality`, `size_bytes`) und je nach Ereignis
die Dateien (`file_paths`), den Grund eines hängenden Imports (`status_messages`) oder die
Meldung der Gesundheitsprüfung. Ein unbekanntes Ereignis kommt als `unknown` an. Das
Test-Ereignis enthält einen erfundenen Titel; der Adapter lässt ihn weg.

Sonarr schickt bei einem Download mit mehreren Dateien je Datei ein `import` und am Ende ein
`importComplete`.

**Den Webhook im Dienst eintragen:** `create_webhook(WebhookSpec(name=…, url=…))` legt in
Radarr oder Sonarr eine Benachrichtigung der Art „Webhook“ an, `webhooks()` listet die
vorhandenen, `delete_webhook(id)` entfernt eine. Voreingestellt sind die Ereignisse, die
Filmarr für sein Bild von Titeln und Downloads braucht (`DEFAULT_WEBHOOK_EVENTS`: alles außer
Umbenennen und Updates).

- Der Dienst ruft die Adresse beim Anlegen einmal mit einem Test-Ereignis auf und lehnt den
  Eintrag ab, wenn dort niemand antwortet. Die Adresse muss also aus Sicht von Radarr und
  Sonarr erreichbar sein. `test=False` speichert ohne diesen Aufruf.
- Radarr und Sonarr können ihre Aufrufe nicht signieren. Sie schicken Benutzername und Passwort
  (HTTP Basic) oder feste Header mit. Ein Token gehört in `password` oder `headers`, nicht in
  die Adresse: Die Adresse zeigt der Dienst offen in seiner Oberfläche. Filmarr nimmt die
  Aufrufe unter `<Adresse von Filmarr>/api/hooks/radarr` und `/api/hooks/sonarr` an und
  erwartet das Geheimnis der Verbindung als Passwort (HTTP Basic) oder als
  `Authorization: Bearer …` ([verbindungen.md](verbindungen.md#webhooks)).
- Eigene Header kennen nur neuere Versionen der Dienste.
- `WebhookRegistration` enthält nie das Passwort oder die Werte der Header, nur ob es ein
  Passwort gibt und wie die Header heißen.

## Verlauf

Radarr und Sonarr benennen dieselben Ereignisse verschieden. `HistoryEvent` hat für beide ein
Wort, der Adapter übersetzt in beide Richtungen (Antworten tragen das Wort, Filter die Nummer):

| `HistoryEvent`           | Radarr (Nummer)              | Sonarr (Nummer)              |
| ------------------------ | ---------------------------- | ---------------------------- |
| `grabbed`                | `grabbed` (1)                | `grabbed` (1)                |
| `downloadFolderImported` | `downloadFolderImported` (3) | `downloadFolderImported` (3) |
| `downloadFailed`         | `downloadFailed` (4)         | `downloadFailed` (4)         |
| `downloadIgnored`        | `downloadIgnored` (9)        | `downloadIgnored` (7)        |
| `fileDeleted`            | `movieFileDeleted` (6)       | `episodeFileDeleted` (5)     |
| `folderImported`         | `movieFolderImported` (7)    | `seriesFolderImported` (2)   |
| `fileRenamed`            | `movieFileRenamed` (8)       | `episodeFileRenamed` (6)     |

Ein Ereignis, das der Adapter nicht kennt, kommt als `unknown` an und bricht nichts ab.

## Fehler und Zeitlimits

- Lehnt der Dienst einen Aufruf ab (HTTP 4xx), steht sein eigener Wortlaut in der Meldung:
  `Radarr 4K: Couldn't find requested release in cache, try searching again (HTTP 404)`. Der
  Text wird auf 300 Zeichen gekürzt, bekannte Zugangsdaten werden maskiert.
- Fehlermeldungen nennen den Namen der Verbindung und den Status, nie die Adresse.
- Ein Aufruf wartet höchstens 30 Sekunden auf die Antwort. Die ganze Bibliothek (`movies`,
  `all_series`, `episodes`), die interaktive Suche und `grab` dürfen 120 Sekunden brauchen,
  weil die Dienste dabei auf alle Indexer warten.

## Was die Adapter nie lesen

- Download-Links, Magnet-Links und die `downloadUrl` im Verlauf: Sie enthalten Passkeys oder
  den API-Key von Prowlarr.
- Benutzername, Passwort und API-Key der Download-Clients, die Radarr und Sonarr kennen. Von
  einem Download-Client kommen nur Name, Art, Adresse, Kategorien und Schalter an.
- Die lokale Adresse des Posters (sie braucht den API-Key). `poster_url` ist die öffentliche
  Adresse bei TMDB oder TheTVDB.

`Release.guid` wird für `grab` gebraucht und ist bei manchen Indexern selbst ein Link. Sie
gehört deshalb nicht in Logs und nicht in den Verlauf von Filmarr.

## Tests

`backend/tests/integrations/managers/`: `FakeArr` in `support.py` spielt den Dienst hinter
`httpx.MockTransport`, die Antworten liegen als JSON unter `fixtures/radarr/` und
`fixtures/sonarr/`. Titel, Adressen und Schlüssel darin sind erfunden. `test_radarr.py` prüft
auch den gemeinsamen Teil, `test_sonarr.py` nur, was Sonarr anders macht.

## Für den Probebetrieb offen

Die Adapter sind gegen die API-Beschreibungen und den Quelltext der Dienste gebaut, aber noch
nie gegen eine echte Instanz gelaufen. Beim Probebetrieb zu prüfen:

- Stimmen die Antworten der eingesetzten Versionen mit den Testdaten überein (vor allem Queue,
  Verlauf und manueller Import)?
- Nimmt der Dienst einen manuellen Import mit der Qualität an, wie der Adapter sie
  zurückschickt (Nummer, Name, Quelle, Auflösung, Revision)?
- Lädt `grab` einen abgelehnten Treffer und einen Treffer ohne Zuordnung, wenn der Titel
  mitgegeben wird?
- Reichen 120 Sekunden für die interaktive Suche mit allen Indexern?
- Wie groß wird die Queue im Alltag? Voreingestellt sind 200 Einträge je Seite.
- Sagen die Meldungen in `status_messages` einem Menschen genug, oder braucht die Diagnose
  eigene Erklärungen dazu?
- Legt Radarr einen Film an, wenn nur die TMDB-Nummer, das Profil und der Stammordner
  mitkommen? Setzt Sonarr die Überwachung der Staffeln so, wie `monitor` es sagt?
- Kennen die eingesetzten Versionen eigene Header für Webhooks, und kommen die Ereignisse so
  an, wie die Testdaten sie zeigen (vor allem `ManualInteractionRequired` und bei Sonarr der
  Unterschied zwischen einer Datei und dem ganzen Download)?
- Erreichen Radarr und Sonarr die Adresse von Filmarr aus ihrem Netz?
