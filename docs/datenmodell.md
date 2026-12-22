# Datenmodell: Titel und was die Dienste über sie wissen

Filmarr hält eine kleine eigene Abschrift dessen, was Radarr, Sonarr, Seerr, Jellyfin, Bazarr,
SABnzbd und qBittorrent über Filme und Serien wissen (FP-11). Seiten, API und Hermes lesen nur
diese Abschrift; der Abgleich ([abgleich.md](abgleich.md)) hält sie aktuell. Modelle:
`backend/src/filmarr/db/models/titles.py` und `sync.py`, Migration `0005`.

## Überblick

Ein **Titel** ist ein Film oder eine Serie, genau einmal, egal wie viele Dienste ihn kennen.
Darunter hängt, was jeder Dienst meldet:

| Tabelle | Eine Zeile je | Woher | Schlüssel |
| --- | --- | --- | --- |
| `titles` | Film oder Serie | alle | `(kind, tmdb_id)`, `(kind, tvdb_id)` |
| `title_instances` | Eintrag in Radarr oder Sonarr | Radarr, Sonarr | `(connection_id, service_id)` |
| `requests` | Anfrage in Seerr | Seerr | `(connection_id, service_id)` |
| `queue_items` | Eintrag der Queue (bei Serien je Folge) | Radarr, Sonarr | `(connection_id, service_id)` |
| `downloads` | Download im Client | SABnzbd, qBittorrent | `(connection_id, download_id)` |
| `library_items` | Film oder Serie in Jellyfin | Jellyfin | `(connection_id, item_id)` |
| `subtitle_states` | Film oder Serie, dem Untertitel fehlen | Bazarr | `(connection_id, kind, service_id)` |
| `sync_states` | Quelle des Abgleichs | Abgleich | `source` |
| `problems` | Eingriff: was ohne einen Menschen nicht weitergeht | Eingriffe ([eingriffe.md](eingriffe.md)) | `key` (eindeutig unter den nicht geschlossenen) |
| `media_accounts` | Konto in Jellyfin | Wiedergaben ([wiedergaben.md](wiedergaben.md#tabellen)) | `(connection_id, user_id)` |
| `playbacks` | Eine Wiedergabe eines Films oder einer Folge | Wiedergaben | `id` |
| `watch_states` | Letzter Stand eines Kontos für einen Film oder eine Folge | Wiedergaben | `(connection_id, user_id, item_id)` |
| `ai_calls` | Aufruf an ein Sprachmodell, mit Anfrage, Antwort, Tokens, Kosten ([ki.md](ki.md#leitplanken)) | KI | `id` |

Regeln für alle Tabellen unter `titles`:

- Jede Zeile trägt `connection_id`. Wird eine Verbindung gelöscht, gehen ihre Zeilen mit
  (`ON DELETE CASCADE`). Der nächste langsame Abgleich rechnet danach den Stand aller Titel neu.
- `title_instances` und `requests` hängen immer an einem Titel (`title_id` Pflicht, Löschen des
  Titels löscht sie). Queue, Downloads, Jellyfin und Bazarr dürfen `title_id` leer lassen: Diese
  Zeilen sind **nicht zugeordnet** und bleiben sichtbar (ein Heimvideo in Jellyfin, ein alter
  Torrent, den keine Queue nennt, ein Release, das Radarr keinem Film zuordnen konnte).
- `first_seen_at` ist, wann Filmarr die Zeile zum ersten Mal sah, `synced_at` der letzte
  Abgleich, der sie bestätigt hat.
- Titel werden nicht gelöscht. Kennt kein Dienst einen Titel mehr, steht er auf `removed`; sein
  Verlauf bleibt lesbar.

## `titles`

| Spalte | Bedeutung |
| --- | --- |
| `kind` | `movie` oder `series` |
| `tmdb_id`, `tvdb_id`, `imdb_id` | Kennungen. Jede darf fehlen, bis ein Dienst sie nennt (eine Serie aus Sonarr kommt oft nur mit TVDB). TMDB und TVDB sind je Art eindeutig. |
| `name`, `sort_name`, `original_name`, `year` | Name und Jahr. Radarr und Sonarr bestimmen sie, Seerr und Jellyfin füllen nur Lücken. `sort_name` ohne führenden Artikel, klein geschrieben. |
| `poster_url` | Öffentliche Adresse des Posters, wie der Dienst sie meldet (TMDB, TheTVDB). Der Browser lädt sie nie direkt. |
| `status` | Stand in einem Wort (unten), für Listen, Filter und Hermes |
| `stage` | Weitester erreichter Schritt der Spur |
| `progress` | 0,0 bis 1,0, solange etwas lädt |
| `problem`, `problem_detail` | Warum der Titel hängt, als Code, und die Worte des Dienstes |
| `status_changed_at` | Wann sich `status` zuletzt geändert hat |

`status`, `stage`, `progress` und `problem` sind abgeleitet: `core/titles/track.py`
(`compute_track`) rechnet sie aus den Zeilen darunter, gespeichert werden sie nur, damit Listen
danach filtern und sortieren können.

### Stand in einem Wort (`status`)

| Wert | Bedeutung |
| --- | --- |
| `requested` | Anfrage wartet auf Freigabe |
| `declined` | Anfrage abgelehnt, sonst nichts da |
| `approved` | Freigegeben, aber noch nicht in Radarr oder Sonarr |
| `wanted` | In Radarr/Sonarr und überwacht, aber noch nichts geladen |
| `unmonitored` | In Radarr/Sonarr ohne Datei und nicht überwacht: Es passiert nichts |
| `upcoming` | Überwacht, aber noch nicht erschienen (Film vor dem Start, Staffel vor der Ausstrahlung) |
| `downloading` | Ein Download läuft (auch: hängt oder ist fehlgeschlagen, dann mit `problem`) |
| `importing` | Geladen, Radarr/Sonarr importiert gleich oder wartet auf einen Menschen |
| `imported` | Datei liegt da, Jellyfin zeigt sie noch nicht |
| `partial` | Serie, von der Folgen da sind und weitere fehlen |
| `available` | In Jellyfin. Bazarr vermisst noch Untertitel oder ist nicht verbunden |
| `complete` | In Jellyfin, kein Untertitel fehlt |
| `removed` | Kein Dienst kennt den Titel mehr |

### Probleme (`problem`)

| Code | Bedeutung |
| --- | --- |
| `import_blocked` | Radarr/Sonarr kann den Download nicht importieren und wartet auf einen Menschen |
| `queue_warning` | Radarr/Sonarr melden eine Warnung zum Download |
| `download_failed` | Der Download ist fehlgeschlagen |
| `stalled` | Ein Torrent bekommt keine Daten |
| `request_failed` | Seerr konnte die Anfrage nicht an Radarr/Sonarr geben |

### Die Spur

Schritte in dieser Reihenfolge: `requested`, `approved`, `found`, `downloading`, `imported`,
`available` (in Jellyfin), `subtitles`. Jeder Schritt hat einen Zustand: `done`, `current`
(daran wird gerade gearbeitet oder es wartet jemand), `pending`, `skipped` (gilt nicht: ohne
Anfrage direkt in Radarr angelegt, oder kein Bazarr verbunden) oder `failed` (abgelehnt).

Ein Titel, der direkt in Radarr oder Sonarr angelegt wurde, beginnt bei „gefunden“. Serien haben
zusätzlich je Staffel Zahlen: Folgen, die zählen (`episodes`, ausgestrahlt und überwacht oder mit
Datei), Folgen mit Datei (`files`), alle Folgen (`total`), Folgen in Jellyfin, in der Queue und
ohne Untertitel. „12 von 20 Folgen“ ist `files` von `episodes`. Specials (Staffel 0), die
niemand überwacht, zählen nicht.

## Die Tabellen der Dienste

**`title_instances`** (Radarr, Sonarr): `service_id` (Kennung im Dienst), `monitored`, `status`
(wie der Dienst ihn nennt), `quality_profile` (Name), `has_file`, `quality`, `size_bytes`,
`episode_file_count`, `episode_count`, `seasons` (Liste mit `season`, `monitored`, `files`,
`episodes`, `total`, `size` (Bytes auf der Platte, seit FP-25; fehlt in Zeilen vor dem nächsten
Abgleich), `next_airing`), `released_at` (Film: digital, sonst physisch, sonst Kino),
`path`, `slug` (Serie: Name in den Adressen von Sonarrs Weboberfläche, seit Migration `0006`),
`added_at`, `file_added_at`.

**`requests`** (Seerr): `service_id`, `status` (`pending`, `approved`, `declined`, `failed`,
`completed`), `media_status`, `is_4k`, `seasons` (angefragte Staffeln), `requested_by_id`,
`requested_by_name`, `decided_by_name`, `is_auto_request`, `requested_at`, `changed_at`.

**`queue_items`** (Radarr, Sonarr): `service_id` (Kennung der Queue), `item_id` (Film oder
Serie im Dienst), `download_id` (klein geschrieben), `release`, `season_number`,
`episode_number`, `status`, `tracked_state`, `tracked_status`, `messages` (die Gründe, nicht die
Überschrift), `error`, `protocol`, `download_client`, `indexer`, `quality`, `size_bytes`,
`size_left_bytes`, `progress`, `estimated_completion`, `added_at`. Ein Staffelpaket von Sonarr
sind mehrere Zeilen mit derselben `download_id`. Ein Eintrag ohne `download_id` ist eine
Verzögerung (Delay Profile), noch kein Download.

**`downloads`** (SABnzbd, qBittorrent): `download_id` (klein geschrieben, wie in der Queue),
`protocol`, `name`, `category`, `state` (`queued`, `downloading`, `stalled`, `paused`,
`processing`, `completed`, `seeding`, `error`), `client_state` (Wort des Clients), `stage`,
`progress`, `size_bytes`, `remaining_bytes`, `speed`, `eta_seconds`, `error`, `details`
(Torrent: Seeder, Verhältnis; Usenet: wiederholbar), `added_at`, `completed_at`. `title_id`
kommt aus der Queue, die den Download nennt, oder aus dem Verlauf von Radarr/Sonarr.

**`library_items`** (Jellyfin): `item_id`, `kind`, `name`, `year`, `tmdb_id`, `tvdb_id`,
`imdb_id`, `url` (Link für Menschen), `episode_count`, `seasons` (`{"1": 10, "2": 8}`, Folgen
je Staffel, Doppelfolgen zählen doppelt), `added_at` (bei Serien: neueste Folge), `size_bytes`
und `season_sizes` (Größe laut Jellyfin, vom vollen Abgleich: alle Filme und die Serien, von
denen Sonarr keine Dateien hat; sonst leer).

**`subtitle_states`** (Bazarr): `kind`, `service_id` (Radarr- oder Sonarr-Kennung, Bazarr
kennt keine TMDB), `name`, `missing` (Sprachen wie `de`, `en:forced`, `en:hi`),
`episodes_missing`, `seasons` (`{"1": 2}`, Folgen ohne Untertitel je Staffel). Fehlt nichts
mehr, verschwindet die Zeile.

**`sync_states`**: `source` (zum Beispiel `radarr.queue`), `connection_id` (für welche
Verbindung der Stand gilt), `next_run_at`, `last_run_at`, `last_ok_at` (leer: Die Quelle hatte
noch keinen erfolgreichen ersten Lauf), `failures` (Fehler in Folge), `last_error`, `cursor`
(wo das Lesen stehen blieb).

## Ereignisse

Der Abgleich schreibt diese Ereignisse in den Verlauf (`events`), jedes genau einmal
([abgleich.md](abgleich.md#ereignisse-genau-einmal)). Alle tragen `title_id`, die Verbindung, die
es meldete, als `connection_id`, und in `data` immer `kind`, `name`, `year`, `tmdb_id`,
`tvdb_id`, `imdb_id`. `message` ist der deutsche Satz; was eine andere Sprache oder Hermes
braucht, steht in `data`. `occurred_at` ist die Zeit, die der Dienst nennt, sonst die Zeit des
Abgleichs, der es bemerkte.

| Ereignis | Wann | Weitere Felder in `data` |
| --- | --- | --- |
| `title.added` | Ein Titel ist neu in Radarr oder Sonarr | `service` (`radarr`, `sonarr`), `service_id` |
| `title.removed` | Ein Titel ist aus Radarr oder Sonarr verschwunden | `service`, `service_id` |
| `request.created` | Neue Anfrage in Seerr | `request_id`, `status`, `is_4k`, `seasons`, `requested_by`, `requested_by_id`, `decided_by` |
| `request.approved` | Anfrage freigegeben | wie `request.created` |
| `request.declined` | Anfrage abgelehnt | wie `request.created` |
| `request.failed` | Seerr konnte die Anfrage nicht weitergeben | wie `request.created` |
| `release.grabbed` | Radarr/Sonarr hat ein Release geladen | `download_id`, `release`, `quality`, `indexer`, `download_client`, `protocol`, `size_bytes`, `reason`, `seasons`, `episodes` (Liste mit `season`, `episode`) |
| `download.failed` | Der Download ist fehlgeschlagen | wie `release.grabbed`, `reason` mit dem Grund |
| `title.imported` | Radarr/Sonarr hat importiert | wie `release.grabbed` |
| `title.available` | In Jellyfin, oder neue Folgen in Jellyfin | `item_id`, `url`, `episodes` (Serie: alle in Jellyfin), `new_episodes`, `new_seasons` (Staffeln mit neuen Folgen), `seasons` |
| `subtitles.complete` | Bazarr vermisst keinen Untertitel mehr | `languages` (die zuletzt fehlenden) |

Wie sie als Benachrichtigung erscheinen (Gruppe, Titel, englischer Text), steht in
[benachrichtigungen.md](benachrichtigungen.md#ereignisse) und
`core/notifications/events/titles.py`. Ein Staffelpaket ist **ein** Ereignis mit seinen Folgen
in `data`, auch wenn Sonarr für jede Folge einen Eintrag im Verlauf hat.

## Für den Probebetrieb offen

- Ob die Felder von Radarr, Sonarr und Seerr in echten Versionen so ankommen, wie die Adapter
  es aus der Dokumentation annehmen (`released_at`, `tracked_state`, Staffeln einer Anfrage).
- Ob ein echtes Jellyfin TVDB-Kennungen liefert (nur mit Plugin). Ohne findet Filmarr Serien
  über TMDB und IMDb; eine Serie, die Sonarr nur mit TVDB kennt, wird erst zusammengeführt,
  wenn Seerr oder Jellyfin beide Kennungen nennt.
- Wie groß die Abschrift bei einer großen Bibliothek wird und wie lange der langsame Abgleich dafür
  braucht.
