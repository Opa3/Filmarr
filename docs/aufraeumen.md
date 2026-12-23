# Aufräumen

Filmarr schlägt vor, was Platz freigeben könnte, sagt warum und wie viel frei würde (FP-21.1).
Ein Admin entscheidet je Vorschlag: übergehen oder löschen. **Gelöscht wird nie von selbst**, nur
nach der Nachfrage aus den Eingriffen ([eingriffe.md](eingriffe.md#löschen)). Gelöscht wird in
Radarr und Sonarr: Seedet ein Torrent dieselben Dateien noch (Hardlink), bleibt ihr Platz
belegt, bis er aus dem Download-Programm entfernt ist.

Code: `backend/src/filmarr/core/cleanup/` (Regeln, Übergehen), API `api/v1/cleanup.py`, Tabelle
`cleanup_dismissals` (`db/models/cleanup.py`, Migration `0010`), Einstellungs-Abschnitt `cleanup`
(`core/settings/sections/cleanup.py`), Seite `frontend/src/routes/cleanup/`, Bausteine unter
`frontend/src/lib/cleanup/`.

## Woher die Vorschläge kommen

Die Vorschläge bauen auf „Nicht mehr angeschaut“ auf ([wiedergaben.md](wiedergaben.md#nicht-mehr-angeschaut),
`find_unwatched`). Jede Regel ist ein Filter dieser Ansicht; was „angeschaut“ heißt, steht dort
(angefangen zählt, Wiedergaben aus Filmarr und der letzte Stand aus Jellyfin). Filmarr rechnet
die Vorschläge bei jedem Aufruf neu aus und speichert nur, was übergangen wurde.

**Nur aus aktuellen Daten.** Ist „Wiedergaben mitschreiben“ aus, oder ließ sich der Stand aus
Jellyfin zwei Tage lang nicht lesen (sonst alle sechs Stunden), schlägt Filmarr nichts vor und
sagt auf der Seite warum (`paused`: `off` oder `stale`). Sonst gälte eben Gesehenes als lange
nicht angeschaut.

Geprüft wird alles mit Dateien, auch was **nur in Jellyfin** liegt (von Hand kopiert, aus der
Zeit vor Radarr). Größe und Alter nennt dann Jellyfin, die Größe seit dem nächsten vollen
Abgleich der Mediathek. Solche Vorschläge lassen sich übergehen, aber nicht von hier löschen:
Filmarr löscht nur über Radarr und Sonarr. Die Zeile sagt das und führt nach Jellyfin. Einträge
ohne TMDB-, TVDB- oder IMDb-Kennung (Heimvideos) werden nie vorgeschlagen.

**Nicht in Jellyfin gefunden** wird nie vorgeschlagen: Findet Filmarr zu einem Titel mit
Dateien keinen Eintrag in Jellyfin und keine Wiedergabe, weiß es nicht, ob er angeschaut wurde
([wiedergaben.md](wiedergaben.md#nicht-mehr-angeschaut)). Die Seite nennt die Zahl
(`checked.unknown`).

| Regel | Grund | Bedingung |
| --- | --- | --- |
| `never` | Nie angeschaut | Niemand hat ihn je angefangen, und er ist seit `never_months` da (bei Filmen seit die Datei da ist, laut Radarr oder früher laut Jellyfin; bei Serien seit der ältesten vorhandenen Folgendatei) |
| `long_ago` | Lange nicht angeschaut | Jemand hat ihn angeschaut, aber seit `watched_months` niemand mehr. Gesehen ohne bekannten Zeitpunkt gilt als lange her |
| `large` | Groß und länger nicht angeschaut | Belegt mindestens `large_gb` und wurde seit `large_months` nicht angeschaut; nie angeschaut nur, wenn er so lange da ist |

- Ein Film oder eine Serie bekommt **einen** Vorschlag mit der ersten Regel, die passt, in der
  Reihenfolge der Tabelle.
- **Staffeln:** Ist eine Serie nicht als Ganzes vorgeschlagen, kann eine einzelne Staffel
  vorgeschlagen werden, mit `long_ago` oder `large`, und nur, wenn jemand diese Staffel
  angeschaut hat. Eine Staffel, die nie jemand angefangen hat, ist oft die nächste, die geschaut
  wird; außerdem weiß Filmarr nicht, wann eine einzelne Staffel kam. Nie angeschaute Staffeln
  kommen deshalb nur mit der ganzen Serie. Mit `seasons` aus gibt es nur ganze Serien.
- **Neu Hinzugefügtes** wird nicht vorgeschlagen, solange es niemand geschaut hat und es kürzer
  als die Zeit der Regel da ist.
- **Leere Liste:** Ohne Filter auf einen Grund sagt die Seite, wie viele Filme oder Serien mit
  Datei geprüft wurden, wie viele davon in der letzten Zeit angeschaut wurden und wie viele
  noch zu neu sind (`checked` in der API). Eine junge Mediathek hat oft gar keinen Vorschlag.
- Je Vorschlag: Grund in einem Satz, Platz, der frei würde (Größe aus Radarr oder Sonarr, bei
  Staffeln aus Sonarr seit FP-25), wer ihn zuletzt angeschaut hat, wer ihn in Seerr gewünscht
  hat, bei Serien die Zahl der Folgen mit Datei.

## Übergehen

„Übergehen“ nimmt einen Vorschlag von der Liste, **bis sich daran etwas ändert**: Filmarr merkt
sich, wie er aussah (Größe, Folgen mit Datei, angeschaut oder nicht, wann zuletzt). Ändert sich
eins davon (ein Upgrade, neue Folgen, jemand schaut ihn), kommt er wieder, wenn er dann noch
eine Regel erfüllt. Dass nur Zeit vergeht, ändert nichts. Eine übergangene Serie bringt auch ihre
Staffeln nicht auf die Liste.

Die Ansicht „Übergangen“ zeigt alles Übergangene, das sich nicht geändert hat, mit „Wieder
vorschlagen“.

## Löschen

Nur ausdrücklich, über den Weg aus FP-14 (`POST /api/v1/deletions/plan`, dann
`POST /api/v1/deletions` mit dem Code), immer **mit den Dateien**: Ein Titel, der nur aus Radarr
oder Sonarr verschwindet, gibt keinen Platz frei.

1. „Löschen …“ fragt Radarr oder Sonarr, was der Titel jetzt hat, und zeigt den Satz aus dem
   Plan: Titel, Ordner, Dateien, Größe („Radarr löscht „Blade Runner 2049 (2017)“ und den Ordner
   /movies/… samt Dateien (die Filmdatei, 52 GB).“).
2. „Jetzt mit Dateien löschen“ löscht genau das. Hat sich der Titel inzwischen geändert oder ist
   der Code abgelaufen (10 Minuten), löscht Filmarr nicht und sagt es.
3. Danach gleicht Filmarr Radarr oder Sonarr gleich ab (wie nach jedem Löschen); der Vorschlag
   verschwindet mit dem Abgleich. Im Verlauf steht `action.title_deleted` mit dem Login.

### Eine Staffel löschen

Ein Vorschlag für eine Staffel hat dasselbe „Löschen …“. Der Plan nennt Staffel, Folgen mit
Datei und Größe, wie Sonarr sie jetzt zählt („Sonarr überwacht Staffel 1 von „Dark“ nicht mehr
und löscht ihre Dateien von der Platte (Folgen mit Datei: 10, 36 GB). Die Serie und ihre anderen
Staffeln bleiben.“). Der zweite Klick macht in Sonarr:

1. die Dateien der Staffel nachschlagen (`GET /api/v3/episodefile?seriesId=`),
2. die Staffel nicht mehr überwachen (die Serie geht mit dieser einen geänderten Staffel zurück,
   wie in Sonarrs eigener Oberfläche; Sonarr nimmt die Folgen mit), damit Sonarr sie nicht neu
   lädt,
3. ihre Episodendateien löschen (`DELETE /api/v3/episodefile/bulk`).

Die Serie bleibt in Sonarr, mit ihrem Ordner und den anderen Staffeln. Im Verlauf steht
`action.seasons_deleted` („Alex hat Staffel 1 von „Dark“ gelöscht, samt Dateien; Sonarr
überwacht sie nicht mehr“). Lehnt Sonarr das Löschen der Dateien ab, nachdem die Staffel schon
nicht mehr überwacht wird, steht genau das im Verlauf, und die Seite meldet den Fehler. Danach
gleicht Filmarr Sonarr ab; eine Staffel ohne Dateien fällt aus den Vorschlägen.

Die API dafür ist dieselbe wie für ganze Titel, mit `seasons`:
`POST /api/v1/deletions/plan` mit `{"title_id", "files": true, "seasons": [1]}` und
`POST /api/v1/deletions` mit denselben Angaben und dem Code. `seasons` gibt es nur mit `files`
(sonst 422), eine Staffel, die Sonarr nicht hat, oder Staffeln eines Films sind 404
`unknown_season`. Ohne `seasons` bleibt alles wie in FP-14.

Über Hermes gibt es nichts Neues: Aufräumen ist nur in der Oberfläche. Löschen über den Agenten
bleibt hinter dem Schalter aus FP-14.

## Einstellungen

Abschnitt `cleanup`, Reiter Einstellungen → Aufräumen:

| Feld | Vorgabe | Wirkung |
| --- | --- | --- |
| `watched_months` | 12 | Gesehen, aber seit so vielen Monaten nicht mehr |
| `never_months` | 6 | Nie angeschaut und seit so vielen Monaten da |
| `large_gb` | 50 | Groß ab so vielen GB (1 GB = 1024³ Bytes) … |
| `large_months` | 4 | … und seit so vielen Monaten nicht angeschaut |
| `seasons` | an | Auch einzelne Staffeln vorschlagen |

Monate sind Kalendermonate, wie in „Nicht mehr angeschaut“.

## Seite

**Aufräumen** in der Seitenleiste unter „Betrieb“ (`/cleanup`), zwischen Aktivität und
Statistik: Hier entscheidet eine Person Vorschlag für Vorschlag, wie bei den Eingriffen. Die
Seite „Wiedergaben“ mit „Nicht mehr angeschaut“ bleibt eine Liste ohne Löschen; „Alles, was nicht
angeschaut wurde“ führt dorthin.

- Oben die Regeln in einem Satz mit „Regeln ändern“, darunter die Filter: Vorschläge oder
  Übergangen, Filme oder Serien, Grund. Die Filter stehen in der Adresse
  (`?kind=movie&rule=never&passed=1`).
- Die größten Vorschläge zuerst. Oben steht, wie viele es sind und wie viel alle zusammen
  freigeben würden.
- Neue Wiedergaben und ein Abgleich von Radarr oder Sonarr laden die Liste neu.

## API

Alle Aufrufe unter `/api/v1/cleanup`, nur für Admins:

| Aufruf | Zweck |
| --- | --- |
| `GET /cleanup` | Vorschläge, die größten zuerst. Filter `kind` (`movie`, `series`), `rule` (`never`, `long_ago`, `large`), `dismissed` (nur Übergangene), `limit` (bis 500), `offset`. Antwort mit `items`, `total`, `total_size_bytes` (alle Treffer), `dismissed` (Zahl der Übergangenen), `rules` (die Schwellen) |
| `POST /cleanup/dismiss` | `{"title_id", "season_number"}` (ohne Staffel: der ganze Titel) übergehen. 404 `not_suggested`, wenn es gerade kein Vorschlag ist |
| `POST /cleanup/restore` | Dasselbe wieder vorschlagen |

Ein Vorschlag (`items[]`) hat `title` (wie in den Listen der Titel), `season_number`, `rule`,
`size_bytes`, `episodes`, `added_at`, `watched`, `last_watched_at`, `last_watched_by`,
`requested_by`, `only_in_jellyfin` und `dismissed_at`. `checked` nennt `titles` (mit Datei, der
gefragten Art), `watched_lately` und `too_new`.

## Von Claude gewählt

Nicht abgestimmt, im Probebetrieb prüfen:

- Die Vorgaben 12 Monate, 6 Monate, 50 GB und 4 Monate, Staffeln an.
- „Sehr groß im Verhältnis zum Anschauen“ heißt hier: groß und eine kürzere Zeit nicht
  angeschaut, nicht ein Verhältnis aus Größe und Zahl der Wiedergaben.
- Ein Vorschlag je Titel mit der ersten passenden Regel; Staffeln nur, wenn jemand sie gesehen
  hat und die Serie nicht als Ganzes vorgeschlagen ist.
- Übergehen gilt, bis sich Größe, Folgen oder Anschauen ändern; Zeit allein holt nichts zurück.
- Löschen von hier immer mit den Dateien.
- Eine Staffel löschen heißt: nicht mehr überwachen und ihre Episodendateien löschen, die Folgen
  bleiben in Sonarr (ohne Datei). Erst die Dateien nachschlagen, dann nicht mehr überwachen, dann
  löschen, damit ein Fehler beim Nachschlagen nichts ändert.
- Seerr fasst Filmarr nach dem Löschen nicht an (kein Setzen auf „gelöscht“ über
  `POST /api/v1/media/{id}/deleted`, kein „Clear Data“): Seerrs eigener Abgleich holt das nach,
  und ob es mehr braucht, zeigt erst der Probebetrieb. „Clear Data“ würde außerdem Seerrs
  Anfragen zum Titel mitnehmen.
- Die Seite unter „Betrieb“ statt als dritte Ansicht der Wiedergaben.

## Für den Probebetrieb offen

Alles lief nur gegen die Demo-Welt und nachgebaute Dienste. Die Demo-Welt zeigt mit den Vorgaben
zwei Vorschläge („Slow Horses“ und „Blade Runner 2049“, beide groß) und lehnt Löschen ab, auch
von Staffeln. Die Aufrufe an Sonarr für Staffeln sind nach Sonarrs API-Beschreibung gebaut und
nur gegen einen nachgebauten Sonarr getestet.

- Ob die Vorgaben bei einer echten Bibliothek sinnvoll viel vorschlagen, und ob die Summe zum
  Speicherplatz passt (Größe aus Radarr und Sonarr, siehe [wiedergaben.md](wiedergaben.md)).
- Wie Seerr nach dem Löschen reagiert: Seerrs eigener Abgleich („Media Availability Sync“)
  setzt einen Titel, den weder Radarr oder Sonarr noch Jellyfin mehr haben, auf „gelöscht“ und
  bietet ihn wieder zum Anfragen an. Bis dahin führt Seerr ihn als verfügbar. Ob eine neue
  Anfrage danach durchgeht, hängt an der alten Anfrage: Laut Quelltext von Seerr blockiert eine
  alte Film-Anfrage, die weder abgelehnt noch abgeschlossen ist, eine neue.
- Ob Jellyfin den gelöschten Titel mit dem nächsten Scan verliert.
- Eine Staffel an einer echten Serie löschen: ob Sonarr die Staffel nicht mehr überwacht und die
  Dateien löscht (auch Dateien mit mehreren Folgen), ob der Ordner `Season NN` leer stehen bleibt
  und ob Sonarrs Papierkorb (falls eingestellt) die Dateien bekommt.
- Ob Seerr die Staffel danach als nicht mehr verfügbar führt und sie sich einzeln wieder anfragen
  lässt; bis Seerrs Abgleich läuft, zeigt Seerr die Serie wohl weiter als verfügbar. Von Hand
  lässt sich der Titel in Seerr über „Clear Data“ in seiner Verwaltung zurücksetzen.
