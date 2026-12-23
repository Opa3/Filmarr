# Wiedergaben

Filmarr schreibt mit, wer wann was in Jellyfin schaut (FP-25). Daraus entstehen die Seite
„Wiedergaben“, „Gesehen von“ auf der Titelseite, „Läuft gerade“ auf der Übersicht und die
Ansicht „Nicht mehr angeschaut“ für die Bereinigung. Das Webhook-Plugin von Jellyfin hilft,
nötig ist es nicht: Ohne Plugin reichen die laufenden Sitzungen und das Aktivitätsprotokoll.

Code: `backend/src/filmarr/core/playback/` (`watcher.py` fragt Jellyfin, `record.py` macht aus
jeder Meldung eine Zeile, `queries.py` liest für Seiten und andere Bereiche), Aufgaben
`jobs/handlers/playback.py`, Tabellen `media_accounts`, `playbacks` und `watch_states`
(`db/models/playback.py`, Migration `0008`), Einstellungs-Abschnitt `playback`
(`core/settings/sections/playback.py`), Demo `demo/watching.py`.

Personen sind Konten von Jellyfin. Filmarr speichert die Kennung des Kontos, nicht nur den
Namen, damit ein umbenanntes Konto dasselbe bleibt und FP-22 die Konten später mit Personen in
Seerr und Keycloak verbinden kann.

## Woher Filmarr es weiß

| Quelle | Wie oft | Was sie sagt | Was ihr fehlt |
| --- | --- | --- | --- |
| Laufende Sitzungen (`GET /Sessions`) | alle 30 Sekunden | Wer was auf welchem Gerät mit welcher App schaut, Position, Pause, direkt oder umgewandelt | Was zwischen zwei Blicken anfängt und endet; der genaue Anfang |
| Aktivitätsprotokoll (`GET /System/ActivityLog/Entries`) | alle 5 Minuten | Anfang und Ende mit Zeitpunkt, Konto und Eintrag | Gerät, Position, ob bis zum Ende geschaut |
| Letzter Stand der Konten (`GET /Users`, `GET /Items?userId=…`) | alle 6 Stunden | Was jedes Konto gesehen oder angefangen hat, wann zuletzt, wie oft | Jede einzelne Wiedergabe |
| Webhook-Plugin (`/api/hooks/jellyfin`) | sofort | Anfang und Ende mit genauem Zeitpunkt, Gerät, App, Position, „bis zum Ende“ | Nur wenn das Plugin eingerichtet ist ([jellyfin.md](jellyfin.md#ereignisse-über-das-webhook-plugin)) |

Jede Quelle hat eine eigene Zeile in `sync_states` (`playback.sessions`, `playback.activity`,
`playback.states`). Eine Quelle, die nicht antwortet, wird wie im Abgleich seltener gefragt und
steht mit ihrem Fehler auf der Übersicht. Jeder Lauf weckt die Live-Updates der Oberfläche.

**Der erste Lauf** liest das ganze Aktivitätsprotokoll, das Jellyfin noch hat (vermutlich 30
Tage), und schreibt für jedes Konto und jeden Film oder jede Folge, die es schon gesehen oder
angefangen hat, eine Wiedergabe zum letzten Zeitpunkt, wenn keine andere Quelle dort eine hat.
So beginnen Auswertungen wie „seit zwei Monaten nicht angeschaut“ nicht bei null. Diese
Wiedergaben haben die Quelle `history`, keinen bekannten Anfang (`start_known` ist falsch) und
kein bekanntes Ende (`end` ist `unknown`).

Mitgeschrieben werden nur Filme und Folgen. Musik, Trailer und Live-TV lässt Filmarr weg.

## Eine Wiedergabe, eine Zeile

Dieselbe Wiedergabe kommt oft zwei- oder dreimal an: als Nachricht des Plugins, in den
Sitzungen und im Protokoll. `record.py` legt jede Meldung zu der Zeile desselben Kontos und
desselben Eintrags, zu der sie gehört, oder legt eine neue an:

- Ein **Anfang** gehört zu der Wiedergabe, die höchstens 2 Minuten davon entfernt begann. Eine
  Wiedergabe, die Filmarr zuerst in den Sitzungen sah, begann irgendwann davor: Ein Anfang bis
  zu 6 Stunden früher wird ihr Anfang.
- Eine **laufende** Wiedergabe in den Sitzungen gehört zur offenen Zeile oder zu einer, die erst
  vor bis zu 3 Minuten aus den Sitzungen verschwand (sie läuft weiter).
- Ein **Ende** schließt die offene Zeile oder macht das Ende einer verschwundenen genau.
- Zwei Wiedergaben desselben Eintrags durch dasselbe Konto zur gleichen Zeit hält Filmarr an
  Sitzung und Gerät auseinander, wo beide Seiten sie kennen.

Eine Wiedergabe endet auf drei Arten (`end`):

| `end` | Bedeutung |
| --- | --- |
| `stopped` | Ein Ende wurde gemeldet (Plugin oder Protokoll) |
| `gone` | Sie verschwand aus den Sitzungen ohne gemeldetes Ende, oder niemand hat sie 15 Minuten lang bestätigt (Jellyfin oder Filmarr waren weg) |
| `unknown` | Aus dem letzten Stand des Kontos, Ende unbekannt |

**Bis zum Ende geschaut** (`completed`) sagt das Plugin selbst. Sonst gilt: ab 90 % der
Laufzeit, wie die Vorgabe „MaxResumePct“ von Jellyfin.

Das Protokoll kennt nur Anfang und Ende, nicht die Position. Wie weit eine solche Wiedergabe
kam, trägt der nächste Lauf des letzten Stands nach: die Position, bei der das Konto aufhörte,
oder „gesehen“. Das gilt nur für die letzte Wiedergabe eines Kontos und Eintrags und nur, wenn
der Stand nicht älter ist als sie.

Kommt ein Titel erst nach der Wiedergabe in den Abgleich (`library_items`), hängt Filmarr die
Wiedergabe beim nächsten Lauf an ihn. Eine Folge hängt an ihrer Serie.

## Tabellen

| Tabelle | Zeile | Eindeutig |
| --- | --- | --- |
| `media_accounts` | Konto in Jellyfin: Name, Admin, gesperrt, letzte Aktivität, `gone_at`, wenn Jellyfin es nicht mehr nennt | `(connection_id, user_id)` |
| `playbacks` | Eine Wiedergabe: Konto (Kennung und Name zur Zeit der Wiedergabe), Eintrag (Film oder Folge mit Serie, Staffel, Folge), Titel, Gerät, App, Art (direkt, umgewandelt), Anfang, Ende und Art des Endes, Position, Laufzeit, Fortschritt, bis zum Ende, Quellen | `id` |
| `watch_states` | Letzter Stand eines Kontos für einen Film oder eine Folge: gesehen, wie oft, wann zuletzt, Position | `(connection_id, user_id, item_id)` |

`playbacks.sources` nennt, welche Quellen die Wiedergabe gesehen haben (`webhook`,
`sessions`, `activity`, `history`).

## Aufgaben

| Aufgabe | Abstand | Zweck |
| --- | --- | --- |
| `playback.watch` | alle 30 Sekunden | Fragt die Quellen, die fällig sind, und schließt Wiedergaben, die niemand mehr bestätigt. Eine Aufgabe, die mit `RetryLater` wiederkommt; der Zeitplan (alle 2 Minuten) holt sie nur zurück, wenn sie endet |
| `playback.hook` | je Nachricht | Schreibt einen Anfang oder ein Ende aus dem Webhook-Plugin mit |
| `playback.purge` | täglich | Löscht Wiedergaben, die länger als die eingestellte Zeit zurückliegen |

## Einstellungen

Abschnitt `playback`:

| Feld | Vorgabe | Wirkung |
| --- | --- | --- |
| `enabled` | an | Aus: Filmarr fragt Jellyfin nicht mehr und schreibt nichts mehr mit. Was schon da ist, bleibt |
| `keep_days` | 365 | Wiedergaben, die länger zurückliegen, löscht `playback.purge`. 0 behält alles. Der letzte Stand der Konten (`watch_states`) bleibt, solange Jellyfin ihn kennt |

## Seiten

- **Wiedergaben** (Seitenleiste unter „Medien“, `/playback`): oben „Läuft gerade“, darunter die
  Personen (wer zuletzt geschaut hat zuerst, wie viel in 30 Tagen, wer gerade schaut; ein Klick
  zeigt nur deren Wiedergaben), dann alle Wiedergaben, die neueste zuerst. Filter: Suche (Film,
  Serie, Folge, Person), Person, Filme oder Folgen, Zeitraum, ein Titel. Die Filter stehen in der
  Adresse (`?user=…&kind=episode&days=30&title=…&q=…`), ein Link führt also direkt zu einer
  Auswahl. Neue Wiedergaben erscheinen von selbst, solange niemand weitere geladen hat.
- **Übersicht:** „Läuft gerade“ zwischen den Eingriffen und den Zahlen, nur wenn etwas läuft.
- **Titelseite:** „Gesehen von“ für Titel in Jellyfin: je Konto zuletzt wann, beim Film zu Ende
  oder wie weit, bei der Serie gesehene Folgen und die letzte. „Alle Wiedergaben“ führt zur
  Seite mit diesem Titel als Filter.
- **Einstellungen → Wiedergaben:** mitschreiben an oder aus, wie lange behalten.

## Nicht mehr angeschaut

Zweite Ansicht der Seite „Wiedergaben“ (`/playback/unwatched`, Umschalter oben): Filme und
Serien mit Dateien, die lange niemand geschaut hat, mit dem Platz, den sie belegen. Dazu
gehört auch, was nur Jellyfin hat („Nur in Jellyfin“, `only_in_jellyfin`). Hier wird
nichts gelöscht; die Liste ist die Grundlage für die Bereinigung (FP-21).

**Nicht in Jellyfin gefunden** (`in_jellyfin: false`): Hat Radarr oder Sonarr Dateien, Filmarr
aber keinen passenden Eintrag in Jellyfin (andere oder fehlende Kennung, Bibliothek nicht
eingelesen) und keine Wiedergabe, dann weiß niemand, ob es angeschaut wurde. Die Zeile sagt das
statt „Nie angeschaut“, der Filter „Nie angeschaut“ lässt sie weg, und die Bereinigung schlägt
sie nicht vor.

Je Zeile: Größe, wann zuletzt angeschaut und von wem (oder „Nie angeschaut“), wann
hinzugefügt, wer es in Seerr gewünscht hat, bei Serien die Zahl der Folgen mit Datei. Oben steht,
wie viele Treffer es sind und wie viel Platz alle zusammen belegen, nicht nur die geladenen.

Alle Filter lassen sich kombinieren und stehen in der Adresse:

| Filter | Adresse | Bedeutung |
| --- | --- | --- |
| Nicht angeschaut seit | `idle=2m` | Seit so vielen Tagen (`d`), Wochen (`w`) oder Monaten (`m`) nicht angeschaut, nie angeschaut eingeschlossen |
| Nie angeschaut | `never=1` | Nur, was nie jemand angefangen hat; ohne „Nicht in Jellyfin gefunden“ |
| Person | `by=<Kennung>` | Nur die Wiedergaben dieses Kontos zählen („hat Anna seit zwei Monaten nicht geschaut“); ohne: jede Wiedergabe |
| Art | `kind=movie`, `kind=series` | Nur Filme oder nur Serien |
| Hinzugefügt vor mehr als | `added=6m` | Länger als so lange da (bei Filmen seit die Datei da ist, laut Radarr oder früher laut Jellyfin; bei Serien seit der ältesten vorhandenen Folgendatei) |
| Mindestens (GB) | `size=10` | Belegt mindestens so viel |
| Gewünscht von | `requested=Anna` | In Seerr von dieser Person gewünscht |
| Staffeln einzeln | `seasons=1` | Serien als eine Zeile je Staffel mit Dateien, sonst eine Zeile für die ganze Serie |
| Sortieren nach | `sort=size`, `watched`, `added` | Größte zuerst, am längsten nicht angeschaut zuerst (nie angeschaut ganz oben), am längsten da zuerst |

Der Umschalter öffnet die Ansicht mit `?idle=2m`: seit zwei Monaten nicht angeschaut. Was erst
vor Kurzem gekommen ist und noch niemand geschaut hat, steht dann auch da (mit „Hinzugefügt vor
…“); „Hinzugefügt vor mehr als“ lässt es weg.

Bei einer Staffel zählt nur, was in dieser Staffel geschaut wurde. Die Größe je Staffel kommt aus
Sonarr und wird seit FP-25 beim Abgleich gemerkt (`size` in `title_instances.seasons`); bis zum
nächsten Abgleich der Serien steht dort „Größe unbekannt“.

Jede Zeile sagt, wie die Wiedergabe steht: „Läuft“, „Pausiert“, „Zu Ende geschaut“,
„Abgebrochen“ (mit „bei 34 %“), „Angefangen“ (aus dem letzten Stand, ohne Position) oder
„Beendet“ (Ende ohne Position). Die Dauer steht nur, wo der Anfang bekannt ist; bei Wiedergaben
aus dem letzten Stand sagt der Tooltip der Zeit, woher sie kommt.

## API

Alle Aufrufe unter `/api/v1/playback`, nur für Admins:

| Aufruf | Zweck |
| --- | --- |
| `GET /playback` | Wiedergaben, der neueste Anfang zuerst. Filter `user` (Kennung des Kontos, mehrfach), `kind` (`movie`, `episode`), `title_id`, `since`, `until` (Anfang), `q`, `running`, `limit` (bis 200), `offset`. Antwort mit `items`, `total` |
| `GET /playback/now` | Was gerade läuft |
| `GET /playback/people` | Die Konten mit Zahl der Wiedergaben, `recent_plays` seit `since` (Vorgabe 30 Tage), letzter Wiedergabe und ob sie gerade schauen |
| `GET /playback/titles/{id}` | „Gesehen von“ für einen Titel |
| `GET /playback/unwatched` | „Nicht mehr angeschaut“. Filter `not_since` (Zeitpunkt), `never`, `by`, `kind` (`movie`, `series`), `added_before`, `min_size` (Bytes), `requested_by`, `per_season`, `sort` (`size`, `watched`, `added`), `descending`, `limit` (bis 500), `offset`. Antwort mit `items`, `total` und `total_size_bytes` (alle Treffer) |
| `GET /playback/unwatched/requesters` | Alle, die in Seerr etwas gewünscht haben |

## Für andere Bereiche

`core/playback/queries.py`:

- `plays_per_title(session, since=, until=, limit=)`: Titel nach Zahl der Wiedergaben in einem
  Zeitraum, mit Zahl der Konten und letzter Wiedergabe. Meistgesehen für die Statistik (#92).
- `last_watched(session, title_ids=None)`: wann jeder gesehene Titel zuletzt geschaut wurde,
  aus Wiedergaben und letztem Stand. Ein Titel, der fehlt, wurde nie gesehen. Grundlage für
  „Nicht mehr angeschaut“ und die Bereinigung (FP-21).
- `find_playbacks`, `running_now`, `people`, `title_watchers`: was die API oben liest.

`core/playback/unwatched.py`:

- `find_unwatched(session, UnwatchedQuery(...))`: die Abfrage hinter „Nicht mehr angeschaut“,
  mit allen Filtern oben. Die Bereinigung (FP-21.1, #95) baut darauf auf, statt eigene Regeln
  für „nicht angeschaut“ zu schreiben. Sie liest nur, sie löscht nichts.
- `requesters(session)`: alle Namen, die in Seerr etwas gewünscht haben.

Ein Titel gilt als gesehen, sobald ihn jemand angefangen hat. Für die Bereinigung ist das die
vorsichtige Seite: Ein angefangener Film wird nicht als „nie gesehen“ vorgeschlagen.

## Datenschutz

Nur Admins sehen Wiedergaben (alle Aufrufe unter `/api` sind nur für Admins, die Seiten auch).
Wiedergaben erscheinen nicht in Benachrichtigungen und nicht in Berichten an Hermes, und Hermes
hat kein Werkzeug dafür. `keep_days` begrenzt, wie lange sie liegen.

## Die Demo-Welt

`FILMARR_DEMO=1` bringt vier Konten (Alex als Admin, Anna, Ben, „Kinder“) und einige Wochen
Wiedergaben (`demo/watching.py`): Alex schaut „Dark“ durch und gerade Staffel 3, Anna
„Severance“ (läuft gerade) und vor gut fünf Monaten „Slow Horses“, Ben vor zehn Wochen den
Anfang von „Babylon Berlin“, „Inception“ wurde zweimal abgebrochen. „Kinder“ hat nie etwas
geschaut, „Shōgun“ hat niemand gesehen. Das Protokoll der Demo reicht 30 Tage zurück, Älteres
kommt aus dem letzten Stand der Konten.

## Von Claude gewählt

Nicht abgestimmt, im Probebetrieb prüfen:

- Die Abstände (Sitzungen 30 Sekunden, Protokoll 5 Minuten, letzter Stand 6 Stunden) und die
  Toleranzen (2 Minuten gleich, 3 Minuten verschwunden und weiter, 15 Minuten ohne Bestätigung
  vorbei, 6 Stunden möglicher Anfang vor dem ersten Blick).
- 90 % gelten als bis zum Ende geschaut, wo das Plugin es nicht sagt.
- Wiedergaben werden ein Jahr behalten.
- Der erste Lauf schreibt Wiedergaben aus dem letzten Stand der Konten. Jellyfin kennt je Konto
  und Eintrag nur den letzten Zeitpunkt, frühere Wiedergaben desselben Eintrags fehlen.
- Angefangen zählt als gesehen.
- „Nicht mehr angeschaut“: Ein Titel, der gesehen wurde, aber ohne bekannten Zeitpunkt (nur
  „gesehen“ in Jellyfin), gilt als lange her und erscheint bei jedem Zeitraum. Monate sind
  Kalendermonate. Der Umschalter beginnt mit zwei Monaten, ohne weitere Filter. Jede Sortierung
  hat ihre eigene Richtung (siehe Tabelle). Titel, deren Dateien weg sind, stehen nicht auf der
  Liste.

## Für den Probebetrieb offen

Alles lief nur gegen den nachgebauten Jellyfin und die Demo-Welt.

- Die Typen der Zeilen im Aktivitätsprotokoll. Filmarr erwartet `VideoPlayback` und
  `VideoPlaybackStopped`; die Namen stammen aus unserer Kenntnis des Quelltexts. Das Gerät
  steht dort nur im übersetzten Text und wird nicht gelesen.
- Wie lange Jellyfin das Protokoll behält (Einstellung „ActivityLogRetentionDays“,
  vermutlich 30 Tage). Davon hängt ab, wie weit der erste Lauf zurückreicht.
- Ob „zuletzt gesehen“ (`LastPlayedDate`) bei Jellyfin der Anfang oder das Ende einer
  Wiedergabe ist, und ob angefangene Einträge mit `IsResumable` vollständig kommen.
- Ob ein API-Key das Aktivitätsprotokoll lesen darf.
- Ob zwei Geräte desselben Kontos mit demselben Film als zwei Wiedergaben erscheinen.
- Wie Wiedergaben aussehen, wenn Jellyfin neu startet oder Filmarr eine Weile aus ist.
- Die Werte des Webhook-Plugins bei Anfang und Ende (siehe [jellyfin.md](jellyfin.md)).
- Ob die Größe je Staffel aus Sonarr (`statistics.sizeOnDisk`) mit dem übereinstimmt, was auf
  der Platte liegt, und ob die Summe von „Nicht mehr angeschaut“ zum belegten Speicherplatz passt.
