# Statistik: Bestand, Downloads, Anfragen, Wiedergaben, Personen und Technik

Die Seite „Statistik“ unter „Betrieb“ hat drei Reiter. **Übersicht** zeigt, was Radarr und
Sonarr halten und was geladen wurde (FP-19.1, #91), wer was angefragt hat und was geschaut wurde
(FP-19.2, #92). **Personen** zeigt, wer wie lange geschaut hat, was Jellyfin dafür umrechnen
musste und wie viel Platz die Anfragen einer Person belegen. **Technik** zeigt Upload und
Download, die Qualität der Indexer und wie sich die Platten füllen. Die Seite liest nur
Filmarrs eigene Tabellen und fragt dafür keinen Dienst. Code: `backend/src/filmarr/api/v1/stats.py`,
`backend/src/filmarr/core/stats/` (`library.py` Bestand, `downloads.py` Downloads, `requests.py`
Anfragen, `watching.py` Wiedergaben, `people.py` Personen, `traffic.py` Upload, Download und
Indexer, `storage.py` Speicher, `sampling.py` und `jobs/handlers/stats.py` das Ablesen,
`periods.py` die Zeiträume), `frontend/src/routes/stats/`, Bausteine in `frontend/src/lib/stats/`
(`StatTile`, `BarList`, `StackedColumns`, `RequestSection`, `WatchSection`, `PeopleTab`,
`TechTab`, `StatsTabs`, `PeriodSelect`, `figures.ts`, `people.ts`, `tabs.ts`), API-Aufrufe in
`frontend/src/lib/api/stats.ts`.

Die Reiter und der Zeitraum stehen in der Adresse (`?tab=people`, `?tab=tech`,
`?period=days`). **Personen** und **Technik** nennen Konten, Geräte und Clients und sind nur für
Admins: Leser sehen die Reiter nicht, und der Server verweigert ihnen die Zahlen.

Auf der Übersicht steht unter dem Bestand die Wahl des Zeitraums. Sie gilt für Downloads,
Anfragen und Wiedergaben, nicht für den Bestand und nicht für „Nie gesehen“. Auf den anderen
Reitern steht sie oben.

## Bestand

Aus Filmarrs Abschrift von Radarr und Sonarr (`title_instances`), so wie der Abgleich sie zuletzt
gelesen hat; nur die Größe der Festplatten stammt aus den Meldungen der Dienste. Entfernte Titel zählen nicht.

- **Filme:** Filme mit Datei, dazu wie viele Radarr insgesamt hat.
- **Serien:** Serien mit mindestens einer Folge als Datei, dazu wie viele Sonarr insgesamt hat.
- **Folgen:** Folgen, die als Datei da sind (Sonarrs `episodeFileCount`, über alle Serien).
- **Belegt:** Größe auf der Platte, Filme und Serien getrennt (Radarrs und Sonarrs
  `sizeOnDisk`), daneben der Anteil an den Festplatten, auf denen die Stammordner liegen. Deren
  Größe kommt aus dem, was der Job `problems.services` zuletzt von Radarr und Sonarr gelesen hat
  (`core/system/readings.py`, `library_capacity`). Liegen Filme und Serien auf derselben
  Festplatte (gleiche Größe und bis auf 1 % gleich viel frei), zählt sie einmal. Ein Anteil fehlt,
  solange nicht gelesen wurde (kurz nach einem Start), ein Dienst nicht antwortet oder keine
  Größe nennt.
- **Filme nach Qualität der Datei:** je Qualität, wie Radarr sie nennt (`Bluray-1080p`,
  `WEBDL-2160p`), Zahl der Filme und ihre Größe; die meisten zuerst. Ab acht Zeilen stehen die
  übrigen zusammen unter „Weitere“.
- **Serien nach Qualitätsprofil:** Sonarr nennt keine Qualität für eine ganze Serie, jede Folge
  hat ihre eigene. Darum stehen Serien nach ihrem Qualitätsprofil (`HD-1080p`), also nach dem,
  was Sonarr für sie holen soll.

## Downloads

Die Queues und die Download-Clients zeigen nur, was gerade da ist. Für Zeiträume zählt Filmarr
seinen Verlauf (`events`), den der Abgleich aus dem Verlauf von Radarr und Sonarr schreibt:

| Zahl | Ereignis | Bemerkung |
| --- | --- | --- |
| Downloads, Usenet, Torrent | `release.grabbed` | einer je Titel und Download, ein Staffelpaket einmal; `data.protocol` sagt Usenet oder Torrent, `data.size_bytes` die Größe des Releases |
| Importiert | `title.imported` | einer je Titel und Download |
| Fehlgeschlagen | `download.failed` | |

- **Zeitraum:** 30 Tage (je Tag), 12 Wochen (je Woche, Montag bis Sonntag) oder 12 Monate (je
  Monat), jeweils mit dem laufenden. Die Wahl steht in der Adresse (`?period=days`, ohne Angabe
  12 Wochen).
- Tage, Wochen und Monate zählen in der Zeitzone des Browsers; die Seite schickt sie mit.
- Zwei Diagramme: Zahl der Downloads und Größe der gestarteten Downloads je Tag, Woche oder
  Monat (auch der fehlgeschlagenen), Usenet und Torrent übereinander. Nennt Radarr oder Sonarr kein Protokoll, kommt eine dritte Reihe
  „Unbekannt“ dazu. Die höchste Säule trägt ihre Summe, Zeiger und Tastatur zeigen jede Säule
  einzeln, „Als Tabelle“ alle Zahlen.
- **Ab wann gezählt wird:** Der Verlauf beginnt, wenn Filmarrs Abgleich zum ersten Mal läuft;
  der erste Lauf merkt sich nur, wo der Verlauf von Radarr und Sonarr steht. Was davor geladen
  wurde, fehlt. Unter den Diagrammen steht das Datum des ältesten gezählten Downloads.
- Die Seite lädt neu, wenn der Abgleich einen Download, Import oder Fehler schreibt.

## Anfragen

Aus Filmarrs Abschrift der Anfragen in Seerr (`requests`); Seerr liefert alle, auch die von vor
Filmarr. Eine Anfrage zählt in dem Zeitraum, in dem sie gestellt wurde.

- **Anfragen:** gestellt im Zeitraum, dazu wie viele abgelehnt wurden.
- **Verfügbar:** in Jellyfin angekommen (siehe unten), oder Seerr sagt es (Anfrage `completed`
  oder Titel `available`).
- **Noch nicht da:** weder verfügbar noch abgelehnt, dazu wie viele noch auf Freigabe warten.
- **Median bis verfügbar** und **Am längsten gedauert** (mit dem Titel): von der Anfrage, bis
  Jellyfin den Titel zeigt.
- **Anfragen je Person:** je Person die Zahl der Anfragen. Gehört das Konto in Seerr einer
  Person (FP-22, [personen.md](personen.md)), zählt es unter ihrem Namen, sonst unter dem Namen,
  den Seerr zeigt; darunter,
  wie viele verfügbar sind, der Median der Dauer und wie viele abgelehnt wurden. Ab acht Personen
  stehen die übrigen unter „Weitere“. Ohne Namen in Seerr: „Ohne Namen“.
- **Dauer bis verfügbar:** die Anfragen mit bekannter Dauer in sechs Stufen: unter 1 Stunde, 1 bis
  6 Stunden, 6 bis 24 Stunden, 1 bis 3 Tage, 3 bis 7 Tage, 7 Tage und mehr.

Wann eine Anfrage ankam, ist das erste `title.available` ihres Titels zur Zeit der Anfrage oder
danach. Der Abgleich schreibt es, wenn Jellyfin den Titel zum ersten Mal zeigt oder neue Folgen
einer Serie, mit der Zeit, zu der Jellyfin sie aufgenommen hat. Bei einer Serie muss die Ankunft
eine der angefragten Staffeln bringen (`data.new_seasons`), sonst zählt die nächste. Was vor dem
ersten Abgleich ankam, hat keine Dauer; unter den Listen steht, seit wann Filmarr sie kennt. Die
Seite lädt neu, wenn der Abgleich eine Anfrage oder eine Ankunft schreibt.

## Wiedergaben

Aus Filmarrs Verlauf der Wiedergaben in Jellyfin (`playbacks`, siehe
[wiedergaben.md](wiedergaben.md)). Eine Wiedergabe zählt in dem Zeitraum, in dem sie begann; nur
Filme und Folgen.

- **Wiedergaben:** Filme und Folgen getrennt.
- **Konten:** wie viele Konten im Zeitraum etwas geschaut haben. Wer was schaut, ist privat: die
  Übersicht nennt nur Zahlen von Konten, nie ihre Namen (Namen stehen im Reiter „Personen“), und
  wie alles unter `/api` sehen sie nur Admins.
- **Bis zum Ende:** Wiedergaben, die Jellyfin als zu Ende geschaut meldet.
- **Meistgesehene Filme** und **Meistgesehene Serien:** je acht, nach Zahl der Wiedergaben im
  Zeitraum (`plays_per_title`); bei Serien zählt jede Folge. Darunter, wie viele Konten den Titel
  geschaut haben und wann zuletzt. Der Name führt zur Seite des Titels.
- **Nie gesehen:** Titel in Jellyfin (nicht entfernt), die niemand je gestartet hat, weder in
  Filmarrs Verlauf noch in dem, was Jellyfin je Konto behält (`last_watched`). Nicht an den
  Zeitraum gebunden. Die Liste zeigt die acht, die am längsten da sind: bei Filmen seit Jellyfin
  sie aufgenommen hat, bei Serien das Früheste, das Filmarr kennt (Jellyfin nennt bei Serien nur
  die neueste Folge, sonst gilt, wann Filmarr den Eintrag zuerst sah).
- Die Seite lädt neu, wenn Filmarr das Aktivitätsprotokoll oder die Stände der Konten liest, nicht
  bei jedem Blick auf die laufenden Wiedergaben (alle 30 Sekunden).

## Personen

Eine Person ist, was [personen.md](personen.md) sagt: ihr Konto in Jellyfin, mit dem sie schaut,
und ihr Konto in Seerr, mit dem sie anfragt. Ein Konto, das niemandem gehört, steht unter seinem
eigenen Namen. Alles beruht auf dem Verlauf der Wiedergaben; ist dieser Verlauf abgeschaltet oder
wird er gerade nicht gelesen, sagt die Seite das.

### Schauzeit und Daten

Aus den laufenden Wiedergaben, die Filmarr alle 30 Sekunden ansieht. Bei jedem Blick wächst
`watched_seconds` um die Zeit seit dem letzten (höchstens 90 Sekunden; was beim letzten Blick
pausiert war, zählt nicht). Die Daten sind Bitrate mal Schauzeit: die der Umwandlung, wenn
Jellyfin umrechnet, sonst die der Spuren der Datei. Sie sind **geschätzt**. „Unterwegs“ ist, was
an eine Adresse außerhalb des Heimnetzes ging (private Bereiche und Link-Local zählen als
daheim). Wiedergaben, die Filmarr nicht laufen sah, zählen Start bis Ende, höchstens so lang wie
der Film; kennt Filmarr sie nur aus dem Stand eines Kontos, zählt keine Zeit.

Grenzen:

- Steht ein Reverse-Proxy vor Jellyfin und kennt Jellyfin ihn nicht (Netzwerk → „Bekannte
  Proxys“), sieht Jellyfin alle Zuschauer als lokal.
- Adressen von Tailscale und anderen VPN mit `100.64.0.0/10` zählen als unterwegs.
- Daten und die Art der Wiedergabe gibt es erst ab der Installation dieser Version; die Seite
  nennt das Datum.

### Direkt oder umgerechnet

Anteile an der Schauzeit mit bekannter Art: **direkt** (auch ein Umpacken in einen anderen
Container), **nur Ton umgerechnet** (`DirectStream`) und **Bild umgerechnet** (`Transcode`, das
kostet den Server). Darunter je Person und Gerät, für die umgerechnet wurde, der häufigste Grund.
Jellyfins Gründe (`VideoCodecNotSupported` und so weiter) fasst die Seite zu wenigen Wörtern
zusammen. „Umgerechnet“ meint hier immer Jellyfins Wiedergabe, nicht das Verkleinern mit Tdarr.

### Platz pro Person

Die Titel, die eine Person in Seerr angefragt hat (abgelehnte nicht) und die auf der Platte
liegen, mit ihrer Größe. Bei Serien zählen die angefragten Staffeln. Fragen zwei dasselbe an,
zählt es bei beiden. „Davon nie angeschaut“ heißt: von niemandem auf dem Server. Titel, die
Jellyfin nicht kennt, zählen nicht als nie angeschaut. Nicht an den Zeitraum gebunden.

## Technik

Alle fünf Minuten liest der Job `stats.sample` die Download-Clients und die Platten ab, weil
kein Dienst diese Zahlen über die Zeit behält. Es gibt keinen Schalter dafür.

### Upload und Download

Je Torrent bzw. Download merkt sich Filmarr, wie viel er zuletzt geladen und hochgeladen hatte
(`traffic_marks`), und zählt den Zuwachs auf den Tag (`traffic_days`, Tage in UTC) mit Client,
Kategorie und Indexer. Gezählt wird nur, was in einer Kategorie von Radarr oder Sonarr liegt oder
lag; Torrents, die nur Ton oder Bücher enthalten, nicht (die zählt AudioARR). Nach der
Installation beginnt das Zählen bei dem, was die Clients dann schon haben: nur der Zuwachs zählt.
Ein Download, den ein Client 90 Tage nicht mehr zeigt, wird vergessen. Bei SABnzbd gibt es nur
Geladenes. Ratio ist hochgeladen durch geladen.

### Indexer-Qualität

Aus dem Verlauf (`events`): je Indexer die gestarteten Downloads (`release.grabbed`), wie viele
importiert wurden und wie viele fehlschlugen. **Erfolgreich** ist importiert durch importiert plus
fehlgeschlagen; laufende und selbst entfernte Downloads zählen weder so noch so. Die Dauer ist
der Median vom Start bis zum Import.

### Speicher-Verlauf

Je Tag ein Stand der Platten mit den Stammordnern (`disk_days`, dieselben Zahlen wie beim
Anteil unter „Belegt“). **Zuwachs pro Woche** ist die Steigung der Ausgleichsgerade über die
letzten 30 Tage, nur über Stände mit derselben Plattengröße; **Voll in** ist der freie Platz
geteilt durch den Zuwachs pro Tag. Beides ab drei Tagen Daten; wächst nichts (unter 1 MB am Tag),
gibt es keine Prognose, und über ein Jahr hinaus steht nur „in über einem Jahr“.

## API

Alles nur für Admins, wie alles unter `/api`. `period` und `tz` gelten für Downloads, Anfragen
und Wiedergaben gleich. `/requests` und `/watching` sagen, wer was angefragt und geschaut hat:
sie bleiben auch dann Admins vorbehalten, wenn andere Logins die Seite sehen dürfen. Verweigert
der Server sie (403), lässt die Seite diese beiden Abschnitte weg und zeigt den Rest. Dasselbe
gilt für die vier Aufrufe der Reiter „Personen“ und „Technik“.

- `GET /api/v1/stats/library`: `disk_bytes` (die Festplatten zusammen, `null`: unbekannt) und
  `kinds` mit je Art (`movie`, `series`) `titles`, `with_files`,
  `episode_files`, `size_bytes`, `disk_bytes` und `groups` (je `name`, `titles`, `size_bytes`; `name` ist
  `null`, wenn der Dienst keine Qualität oder kein Profil nennt).
- `GET /api/v1/stats/downloads?period=days|weeks|months&tz=Europe/Berlin`: `buckets` (je `start`,
  `grabbed` nach `usenet`, `torrent`, `unknown` mit `count` und `size_bytes`, `imported`,
  `failed`), dieselben Summen über alle, `start`, `end` und `since` (der älteste gezählte
  Download). Ohne Angaben 12 Wochen in UTC; eine unbekannte Zeitzone ist 422.
- `GET /api/v1/stats/requests?period=…&tz=…`: `requests`, `available`, `pending`, `underway`,
  `declined`, `measured` (verfügbare mit bekannter Dauer), `median_seconds`, `slowest`
  (`title_id`, `name`, `seconds`), `spread` (sechs Zahlen, je Stufe der Dauer), `people` (je
  `name`, `requests`, `available`, `declined`, `median_seconds`) und `since` (älteste Ankunft im
  Verlauf).
- `GET /api/v1/stats/watching?period=…&tz=…`: `movie_plays`, `episode_plays`, `accounts`,
  `completed`, `movies` und `series` (je `title_id`, `name`, `year`, `plays`, `people`,
  `last_at`), `in_library` und `never` je Art, `never_longest` (je `title_id`, `kind`, `name`,
  `year`, `there_since`) und `since` (älteste Wiedergabe). Keine Namen von Konten.
- `GET /api/v1/stats/people?period=…&tz=…`: `viewers` (je `name`, `movie_seconds`,
  `episode_seconds`, `plays`, `last_at`, `bytes`, `remote_bytes`, `methods`, `reason`), `devices`
  (nur umgerechnete), `methods`, `reason`, `bytes`, `remote_bytes`, `measured_since`, `room`
  (je `name`, `titles`, `size_bytes`, `unwatched_titles`, `unwatched_bytes`), `outdated`,
  `watched_read_at`.
- `GET /api/v1/stats/traffic?period=…&tz=…`: `buckets` (je `start`, `downloaded`, `uploaded`),
  Summen, `categories`, `indexers` (leerer Name: unbekannt) und `since`.
- `GET /api/v1/stats/indexers?period=…&tz=…`: `indexers` (je `name`, `downloads`, `succeeded`,
  `failed`, `median_seconds`, `uploaded`).
- `GET /api/v1/stats/storage?period=…&tz=…`: `buckets` (je `start`, `used_bytes`),
  `total_bytes`, `used_bytes`, `library_bytes`, `growth_per_week`, `days_to_full`, `since`.

## Farben

Usenet ist Blau (`chart-1`), Torrent Orange (`chart-2`), ebenso Geladen Blau und Hochgeladen
Orange (dort nebeneinander, weil sie sich nicht addieren), „Unbekannt“ grau (`fg-faint`); ein Balken
für eine einzelne Reihe hat die Farbe des Textes (`accent`). Blau und Orange sind mit dem Prüfer
des Skills `dataviz` für helles (`#257de0`, `#d9621f`) und dunkles Design (`#338ced`, `#e76624`)
geprüft: unterscheidbar bei Farbfehlsichtigkeit, mindestens 3:1 Kontrast zur Fläche. Säulen sind
höchstens 24 Pixel breit, oben 4 Pixel gerundet, Teile einer Säule durch 2 Pixel Fläche getrennt,
keine Verläufe, kein Leuchten.

## Von Claude gewählt

- Serien nach Qualitätsprofil statt nach Qualität (Sonarr hat keine Qualität je Serie).
- Acht Zeilen je Liste, der Rest unter „Weitere“.
- Die drei Zeiträume 30 Tage, 12 Wochen, 12 Monate, 12 Wochen als Vorgabe; Wochen ab Montag.
- Gezählt wird der Download, wenn er an den Client geht (`release.grabbed`), nicht wenn er fertig
  ist; die Größe ist die des Releases.
- Kein Nachholen von Radarrs und Sonarrs älterem Verlauf: die Zahlen beginnen mit Filmarr.
- Die Farben Blau und Orange und die neuen Farben `chart-1` und `chart-2` in `layout.css`.
- Seite unter „Betrieb“ an Stelle 20, wie in [oberflaeche.md](oberflaeche.md) vorgesehen.
- Ein Zeitraum für Downloads, Anfragen und Wiedergaben zusammen, gewählt unter dem Bestand.
- Eine Anfrage zählt, wann sie gestellt wurde; „verfügbar“ ist die erste Ankunft in Jellyfin
  danach, bei Serien die mit einer angefragten Staffel. Ohne Ankunft im Verlauf gilt Seerrs Wort
  (verfügbar ohne Dauer).
- Median statt Mittelwert für die Dauer (ein Titel, der Wochen hing, verschiebt ihn nicht); die
  sechs Stufen der Dauer.
- Meistgesehen getrennt nach Filmen und Serien, weil bei Serien jede Folge zählt und sie Filme
  sonst immer verdrängen.
- „Nie gesehen“ ohne Zeitraum, sortiert nach dem frühesten bekannten Datum in Jellyfin.
- Auf der Übersicht Konten nur als Zahl, ohne Namen; Namen nur im Reiter „Personen“ für Admins.
- Drei Reiter in der Adresse; Personen und Technik für Leser ausgeblendet.
- Daten geschätzt aus Bitrate mal Schauzeit; „unterwegs“ nach der Adresse, die Jellyfin sieht.
- Upload und Download ohne Kopie in Jellyfin oder im Router: nur was die Clients melden.
- Das Ablesen läuft immer, alle fünf Minuten, ohne Schalter.

## Für den Probebetrieb offen

- Ob echte Radarr und Sonarr in ihrem Verlauf bei jedem Grab Protokoll und Größe nennen
  (sonst landet viel unter „Unbekannt“ oder ohne Größe).
- Ob „Belegt“ zu dem passt, was die Systemseite an belegtem Platz zeigt; Radarr und Sonarr zählen
  nur die Dateien der Bibliothek, keine Downloads, die noch seeden.
- Ob die Qualitäten und Profile einer echten Installation so wenige sind, dass acht Zeilen
  reichen.
- Ob Jellyfins Datum der Aufnahme nah genug an dem liegt, was eine Person als „angekommen“ sieht
  (die Dauer misst bis dahin, nicht bis zum ersten Abgleich danach).
- Ob die Namen in Seerr die Personen gut genug trennen, solange ihre Konten noch keiner Person
  zugeordnet sind.
- Ob 4K-Anfragen vorkommen: sie zählen wie andere, auch wenn die 4K-Fassung später kommt.
- Ob echte Jellyfin-Clients Bitrate und Gründe so nennen wie der Server im Test (nachgesehen an
  Jellyfin 12.4, nicht mit allen Apps), und ob ein Proxy die Adressen verdeckt.
- Ob die Zähler von qBittorrent und SABnzbd auf einer echten Installation zu dem passen, was
  geladen wurde; getestet ist das Ablesen nur mit Beispieldaten.
