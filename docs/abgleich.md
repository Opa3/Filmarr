# Abgleich mit den Diensten

Der Abgleich (FP-11) liest regelmäßig, was Radarr, Sonarr, Seerr, Jellyfin, Bazarr, SABnzbd und
qBittorrent wissen, und hält Filmarrs Abschrift aktuell ([datenmodell.md](datenmodell.md)).
Daraus rechnet er für jeden Titel die Spur und den Stand in einem Wort und schreibt jeden
Schritt einmal in den Verlauf. Code: `backend/src/filmarr/core/sync/` (Quellen, Takte,
Webhooks), `core/titles/` (Zuordnung, Spur, Ereignisse, Abfragen, Poster), Jobs in
`jobs/handlers/sync.py`, API in `api/v1/titles.py`, `requests.py`, `activity.py`, `overview.py`.

## Drei Takte

| Job | Quellen | Abstand |
| --- | --- | --- |
| `sync.fast` | Queue von Radarr und Sonarr, Downloads in SABnzbd und qBittorrent | alle 20 Sekunden, solange etwas lädt, sonst alle 2 Minuten |
| `sync.medium` | neueste Anfragen in Seerr, neuer Verlauf von Radarr und Sonarr, zuletzt Hinzugefügtes in Jellyfin | jede Minute |
| `sync.slow` | alle Titel von Radarr und Sonarr (30 min), Kategorien der Download-Clients (60 min), alle Anfragen in Seerr (60 min), die ganze Bibliothek von Jellyfin (30 min), fehlende Untertitel in Bazarr (15 min) | Job alle 15 Minuten, jede Quelle nach ihrem eigenen Abstand |
| `sync.now` | was ein Webhook oder der Knopf „Jetzt abgleichen“ nennt | 3 Sekunden nach dem Anstoß, kein fester Takt |

- `sync.fast` läuft als wiederkehrender Job alle zwei Minuten. Findet er etwas, das lädt, kommt
  er mit `RetryLater` nach 20 Sekunden wieder (derselbe Job, kein neuer Eintrag in der Queue),
  bis nichts mehr lädt. „Lädt“ heißt: ein Download in `queued`, `downloading` oder `processing`,
  oder ein Queue-Eintrag, der lädt, wartet oder pausiert ist.
- Alle drei starten beim Hochfahren sofort und laufen je höchstens einmal gleichzeitig.
- Die Quellen laufen nacheinander (eine Sperre im `Syncer`), so schreiben nie zwei Quellen
  gleichzeitig an denselben Zeilen.
- Nach jedem Lauf rechnet der Abgleich den Stand der Titel neu, die sich geändert haben; nach
  dem langsamen Takt den aller Titel (so verschwinden auch Zeilen einer gelöschten Verbindung).
- Webhooks machen den Abgleich nur früher. Richtig ist er auch ohne (siehe unten).

## Jede Quelle für sich

Jede Quelle hat eine Zeile in `sync_states`:

- **Erster Lauf**: Kennt eine Quelle eine Verbindung noch nicht (`last_ok_at` leer, oder die
  Zeile gehört einer anderen Verbindung), liest sie nur, was da ist, und schreibt **keine**
  Ereignisse. Ein neues Filmarr meldet also nicht die ganze Bibliothek als Neuigkeit. Beim
  Verlauf von Radarr und Sonarr merkt sich der erste Lauf nur, wo er steht.
- **Fehler**: Scheitert eine Quelle, wartet sie 30 Sekunden, dann 1, 2, 4 Minuten und so weiter,
  höchstens 30 Minuten. Die anderen Quellen laufen weiter. Der Fehler steht in `last_error`
  (ohne Zugangsdaten), ins Protokoll kommt er die ersten Male als Warnung, danach leiser.
- **Ohne Verbindung**: Gibt es keine Verbindung der Art oder ist sie abgeschaltet, wird die
  Quelle still übersprungen. Den Stand der Verbindung zeigt die Seite der Verbindungen.
- **Cursor**: Wo das Lesen stehen blieb (Zeit und letzte Kennung des Verlaufs, Zeit der neuesten
  Anfrage, Kategorien der Clients). Er wird nur nach einem erfolgreichen Lauf gespeichert.

## Zuordnung

Ein Titel ist ein Film oder eine Serie, egal wer ihn meldet (`core/titles/index.py`):

- Gesucht wird nach TMDB, dann TVDB, dann IMDb, je Art (dieselbe Zahl kann ein Film und eine
  Serie sein).
- Wer eine Kennung nennt, die dem Titel fehlt, trägt sie nach. So landen Sonarrs TVDB und Seerrs
  TMDB derselben Serie auf einer Zeile.
- Stellen sich zwei Titel als einer heraus (Sonarr kannte die Serie nur mit TVDB, Jellyfin nur
  mit TMDB, dann nennt Seerr beide), werden sie zusammengeführt; Zeilen und Verlauf ziehen mit.
- Radarr und Sonarr bestimmen Name, Jahr und Poster. Seerr und Jellyfin füllen nur Lücken.
- **Bazarr** kennt keine TMDB: Seine Einträge werden über die Radarr- und Sonarr-Kennung den
  Titeln zugeordnet (die Radarr- und Sonarr-Verbindung, die Filmarr kennt).
- Was keine Kennung hat oder sich nicht zuordnen lässt, bleibt ohne Titel sichtbar.
- Kennt Filmarr einen Film oder eine Serie aus der Queue oder dem Verlauf noch nicht, fragt es
  Radarr oder Sonarr gezielt danach (höchstens zehn je Lauf), statt auf den langsamen Takt zu
  warten. Neue Anfragen aus Seerr ohne Namen fragt es bei Seerr nach (höchstens 20 je Lauf).

## Queue und Downloads

- Queue und Download gehören über `download_id` zusammen, ohne Rücksicht auf Groß- und
  Kleinschreibung (qBittorrent schreibt den Hash klein, Radarr groß).
- Ein Staffelpaket sind mehrere Queue-Einträge mit derselben `download_id`. Der Fortschritt
  zählt den Download einmal, nach Bytes; die Zahl des Clients geht vor die von Radarr/Sonarr.
- Ein Queue-Eintrag ohne `download_id` ist eine Verzögerung (Delay Profile), noch kein Download.
- Welche Downloads zu Filmen und Serien gehören: die in den Kategorien der Verbindung (Option
  `categories`), sonst die Kategorien, die Radarr und Sonarr für diesen Client eingetragen haben
  (`sync.slow` liest sie), und jeder Download, den eine Queue nennt. Alles andere im Client
  (Hörbücher, Musik) lässt Filmarr in Ruhe und speichert es nicht.
- Radarr und Sonarr führen in ihrer Queue auch Downloads, die sie keinem Film und keiner Serie
  zuordnen können („Movie title mismatch“). Filmarr speichert so einen Eintrag nur, wenn der
  Download in einer Kategorie von Radarr oder Sonarr liegt (`core/sync/foreign.py`). Sonst
  gehört er einem anderen Programm im selben Client, etwa einem Hörbuch von AudioARR, und eine
  Eingriffskarte dafür wäre gefährlich: „Download entfernen“ löscht die Dateien. Die Regel gilt
  nur, wenn der Client sicher gelesen wurde: letzter Lauf fehlerfrei und höchstens zehn Minuten
  alt, und nach Kategorien gelesen (`scoped` im Zustand der Quelle). Ohne Kategorien oder bei
  einem Fehler bleibt alles sichtbar. Nach einem Neustart oder einer Pause braucht sie einen
  Takt, bis sie greift.
- Ein Hörbuch, das jemand in eine Kategorie von Radarr oder Sonarr gelegt hat, besteht diese
  Regel, denn es liegt ja in der Kategorie. Deshalb sieht der Abgleich in die Dateiliste jedes
  Torrents, zu dem keine Queue einen Titel kennt (`core/sync/content.py`, qBittorrent
  `torrents/files`, höchstens 40 Torrents je Lauf, jeder nur einmal). Enthält er Audio- oder
  Buchdateien (`m4b`, `mp3`, `epub` …) und keine einzige Videodatei, ist er kein Film und keine
  Serie: Filmarr speichert ihn nicht und zeigt die Queue-Einträge dafür nicht, in welcher
  Kategorie er auch liegt. Das Ergebnis steht im Zustand von `qbittorrent.downloads`
  (`files.audio`, `files.other`) und gilt auch ohne sicheren Lauf, denn was ein Torrent enthält,
  ändert sich nicht. Im Zweifel bleibt der Download sichtbar: bei einer einzigen Videodatei,
  aber auch bei einem Torrent mit nur Archiven oder Textdateien. Bei SABnzbd sieht Filmarr die Dateien nicht, dort
  gilt nur die Regel mit den Kategorien.

## Ereignisse genau einmal

Ereignisse schreibt nur der Abgleich, nie ein Webhook direkt. Jede Änderung wird erkannt, indem
der Abgleich mit den Zeilen vergleicht, die Filmarr schon hält: Melden Webhook und Abgleich
denselben Schritt oder sehen der schnelle und der volle Blick auf Seerr dieselbe Freigabe, steht
er trotzdem einmal im Verlauf.

- Anfragen: `request.created` für eine neue Anfrage, `request.approved`, `.declined`, `.failed`
  bei einem Wechsel des Status.
- Radarr und Sonarr: `title.added`, `title.removed` beim vollen Lesen; `release.grabbed`,
  `title.imported`, `download.failed` aus ihrem Verlauf, einmal je Titel und Download (geprüft
  am Verlauf, Feld `download_id`). Ein Staffelpaket hat dort einen Eintrag je Folge und kann über
  mehrere Läufe hereinkommen: Es bleibt ein Ereignis.
- Jellyfin: `title.available`, wenn ein Titel zum ersten Mal in Jellyfin ist oder eine Serie
  neue Folgen hat.
- Bazarr: `subtitles.complete`, wenn einem Titel kein Untertitel mehr fehlt.

Felder und Texte: [datenmodell.md](datenmodell.md#ereignisse).

## Webhooks und „Jetzt abgleichen“

Webhooks kommen über die Verbindungen herein (FP-04, `/api/hooks/...`). Der Abgleich hört auf
die von Radarr, Sonarr, Seerr und Jellyfin (`core/sync/webhooks.py`). Ein Webhook ändert selbst
keine Zeile und schreibt kein Ereignis. Er sagt nur, was `sync.now` gleich ansehen soll:

| Webhook | Was `sync.now` ansieht |
| --- | --- |
| Radarr/Sonarr: Grab, manueller Eingriff nötig | Queue und Verlauf des Dienstes, beide Download-Clients |
| Radarr/Sonarr: Import (auch „Import fertig“ bei Sonarr) | dasselbe und den Film oder die Serie einzeln |
| Radarr/Sonarr: Titel angelegt, gelöscht, Datei gelöscht, umbenannt | nur den Film oder die Serie einzeln |
| Seerr: neue, freigegebene, abgelehnte, fehlgeschlagene Anfrage | die neuesten Anfragen |
| Seerr: verfügbar | die neuesten Anfragen und das Neueste in Jellyfin |
| Jellyfin: Eintrag hinzugefügt (Webhook-Plugin) | das Neueste in Jellyfin |
| alles andere (Test, Gesundheit, Wiedergabe, Meldungen) | nichts |

- `sync.now` wartet 3 Sekunden und sammelt so einen Schwall (ein Staffelpaket meldet jede Folge
  einzeln) in einen Lauf. Weitere Anstöße vor dem Lauf hängen sich an denselben Job.
- Die genannten Quellen laufen, auch wenn sie noch nicht dran wären; ihr nächster Termin
  verschiebt sich wie nach einem normalen Lauf.
- Einzelne Filme und Serien fragt `sync.now` direkt bei Radarr oder Sonarr ab (höchstens zehn
  je Dienst und Lauf). Antwortet der Dienst mit 404, ist der Titel dort gelöscht. Das ist nicht
  der volle Lauf: `radarr.titles` und `sonarr.titles` bleiben bei ihrem Termin.
- Wird etwas genannt, während `sync.now` schon läuft, sieht es der nächste mittlere Takt an.
  Was ein Webhook verpasst, findet der nächste reguläre Takt sowieso.
- **„Jetzt abgleichen“**: `POST /api/v1/titles/{id}/sync` sieht einen Titel an (Radarr oder
  Sonarr einzeln, Queue, Verlauf, Downloads, neueste Anfragen, Neuestes in Jellyfin),
  `POST /api/v1/titles/sync` alle Quellen. Beide antworten sofort mit 202 und der Nummer des
  Jobs.

## Lesen: API und Abfragen

Alles hier liest Filmarrs eigene Zeilen, nie einen Dienst (Ausnahme: die Folgen einer Serie).
Die Abfragen stehen in `core/titles/queries.py`, damit die API und Hermes (FP-13, Teil 2:
`get_status`, `list_requests`) dieselben nutzen. Alle Pfade unter `/api/v1`, nur für Admins.

| Pfad | Was |
| --- | --- |
| `GET /titles` | Seite von Titeln: Suche `q` (auch Originaltitel), `kind`, `status` (mehrfach), `problem`, `tmdb_id`, `tvdb_id`, `imdb_id`, `include_removed`, `sort` (`name`, `year`, `added`, `changed`), `descending`, `limit` (höchstens 200), `offset`. Antwort mit `total`. |
| `GET /titles/unmatched` | was sich keinem Titel zuordnen ließ: Queue, Downloads, Jellyfin, Bazarr |
| `GET /titles/{id}` | ein Titel mit Spur (`steps`), Staffeln, Radarr/Sonarr-Eintrag, Anfragen, Queue (je Download ein Eintrag mit seinen Folgen und dem Stand im Client), fehlenden Untertiteln und Verlauf (`timeline`, neueste zuerst) |
| `GET /titles/{id}/poster?size=` | das Poster, siehe unten |
| `GET /titles/{id}/episodes?season=` | die Folgen einer Serie, **jetzt** bei Sonarr gefragt, mit „lädt gerade“ aus der Queue. 409 ohne Sonarr-Verbindung, 502 wenn Sonarr nicht antwortet. |
| `GET /requests?only=` | Anfragen, neueste zuerst, mit dem Titel und seinem Stand. `open`: wartet auf Freigabe oder ist freigegeben und noch nicht in Jellyfin. `waiting`: wartet auf Freigabe. `working`: freigegeben, noch nicht in Jellyfin, nichts hängt. `there`: in Jellyfin (nicht abgelehnt). `problem`: fehlgeschlagen, oder der Titel hängt. `all`. Dazu `kind`, `requested_by`, `limit`, `offset`. |
| `POST /requests/{id}/approve`, `POST /requests/{id}/decline` | Eine wartende Anfrage in Seerr entscheiden, Ablehnen mit `reason` (FP-12, [ueberblick.md](ueberblick.md#anfragen-requests)). |
| `GET /activity/queue` | alles in den Queues, ein Eintrag je Download (ein Staffelpaket ist einer), mit Titel |
| `GET /activity/history` | Verlauf der Titel, neueste zuerst; `type` (mehrfach), `title_id`, `since` |
| `GET /overview` | Titel je Art und Stand, Probleme, wartende Anfragen, Downloads in der Queue, nicht Zugeordnetes, Stand jeder Quelle, zuletzt in Jellyfin Angekommenes |

Jeder Titel trägt `status` (ein Wort), `stage`, `progress` (0 bis 1, solange er lädt),
`problem` mit `problem_detail`, bei Serien `episodes` („12 von 20 Folgen“: `files` von
`episodes`), `jellyfin_url` und `poster`. In der Liste sind das die gespeicherten Werte des
letzten Abgleichs; das Detail rechnet sie frisch.

Folgen werden nicht gespiegelt: Filmarr speichert je Staffel nur die Zahlen (Folgen mit Datei,
gewünschte, alle, Größe auf der Platte, nächste Ausstrahlung). Wer einzelne Folgen sehen will,
bekommt sie von `/titles/{id}/episodes` direkt aus Sonarr.

## Poster

- Radarr, Sonarr und Seerr nennen die Adresse des Posters bei TMDB (seltener TheTVDB oder
  fanart.tv). Der Browser fragt nur Filmarr: `GET /api/v1/titles/{id}/poster`.
- Filmarr holt das Bild beim ersten Bedarf (`integrations/images/`), nur von diesen Servern,
  nur über HTTPS, ohne Weiterleitungen, höchstens 10 MB, nur JPEG, PNG oder WebP, und legt es
  unter `/config/posters/` ab. Danach kommt es von dort.
- Größen: `small` (185 Pixel breit, Listen), `medium` (342, Karten, Vorgabe), `large` (780,
  Seite eines Titels). TMDB skaliert selbst; Bilder anderer Server kommen, wie sie sind.
- Ohne Poster, oder solange der Server nicht antwortet, gibt es einen Platzhalter (SVG mit Name
  und Jahr). Ein Bild, das nicht kam, wird erst nach einer Stunde wieder versucht.
- Der Browser behält ein Poster einen Tag, einen Platzhalter fünf Minuten.
- Der Ordner `posters` lässt sich jederzeit löschen; Filmarr holt die Bilder neu.

## Die Demo-Welt

`backend/src/filmarr/demo/` baut alle acht Dienste nach, mit einer kleinen Welt aus echten Filmen
und Serien in allen Lagen: geladen und vollständig, lädt, Import hängt, Torrent ohne Seeder,
Download fehlgeschlagen, Anfrage fehlgeschlagen oder wartend, Serie in Teilen, Untertitel
fehlen, angekündigt, und Dinge ohne Zuordnung. Die Welt bewegt sich ab ihrem Start ein paar
Minuten lang, damit der Abgleich etwas bemerkt:

| Minute | Was passiert |
| --- | --- |
| 3 | Radarr lädt „Past Lives“ (qBittorrent) |
| 4 | Die Anfrage für „Poor Things“ wird freigegeben, Radarr legt den Film an |
| 6 bis 7 | „Oppenheimer“ ist geladen und importiert |
| 9 | „Oppenheimer“ ist in Jellyfin, deutsche Untertitel fehlen |
| 12 bis 13 | Staffel 2 von „Severance“ (ein Staffelpaket) ist importiert und in Jellyfin |
| 14 | Die Untertitel von „Oppenheimer“ sind da |

Die Welt beginnt, als die Demo-Verbindungen angelegt wurden, und behält diese Zeit über
Neustarts. Sonst spielte jeder Neustart die ersten Minuten noch einmal, und dieselben Folgen
kämen zweimal in Jellyfin an.

**Anfragen in der Demo** (`demo/asked.py`): Die Demo-Seerr sucht, zeigt einen Titel und nimmt
Anfragen an, so dass Hermes über `/mcp` anfragen kann. Fünf Titel hat noch niemand angefragt.
Ab der Freigabe geht jeder seinen eigenen Weg (Minute 1 in Radarr oder Sonarr, 2 gegriffen, 5
geladen, 6 importiert, 7 in Jellyfin):

| Titel | Was passiert |
| --- | --- |
| „The Holdovers“ (Film) | kommt an |
| „Andor“ (Serie, zwei Staffeln) | kommt an, nur die angefragten Staffeln |
| „Aftersun“ (Film) | der Download schlägt in Minute 4 fehl |
| „Drive My Car“ (Film) | der Import hängt ab Minute 5, bis ein Mensch entscheidet |
| „Fallen Leaves“ (Film) | Radarr findet nie ein Release |

Wie bei Seerr wird eine Anfrage gleich freigegeben, wenn der Besitzer des API-Keys für jemanden
anfragt (`approve`) oder die Person selbst freigeben darf; sonst wartet sie, bis
`approve_request` kommt. Diese Anfragen leben nur im Speicher: Nach einem Neustart sind sie weg.
Der durchgehende Test `backend/tests/test_end_to_end.py` spielt sie durch.

**Ausprobieren:** `FILMARR_DEMO=1` mit einem eigenen Konfigurationsordner, zum Beispiel
`FILMARR_DEMO=1 FILMARR_CONFIG_DIR=/tmp/filmarr-demo uv run filmarr`. Filmarr legt dann für jede
Art eine Verbindung an (Adressen unter `.invalid`, nichts verlässt den Rechner) und baut jeden
Adapter aus der Demo-Welt. Die Demo-Sonarr liefert auch die Folgen jeder Serie. Was die Demo
nicht kann (zum Beispiel Releases suchen, die Anfragen der festen Welt freigeben, löschen),
lehnt sie mit einer klaren Fehlermeldung ab. Poster hat
die Demo-Welt keine: Die Seiten zeigen Platzhalter, und Filmarr fragt keinen Bildserver.

**In Tests:** `DemoWorld.at(start, clock)` mit einer eigenen Uhr; `backend/tests/sync/` spielt
damit die Minuten oben durch und prüft, dass jedes Ereignis genau einmal kommt.

## Eigene Entscheidungen

Diese Regeln hat Claude festgelegt; sie lassen sich ändern, wenn der Probebetrieb anderes
zeigt:

- Abstände: 20 s / 2 min schnell, 1 min mittel, 15 bis 60 min je Quelle langsam.
- Pause nach Fehlern 30 s, verdoppelt, höchstens 30 min.
- Ein fehlgeschlagener Download hat den Stand `downloading` mit dem Problem `download_failed`,
  kein eigenes Wort; eine fehlgeschlagene Anfrage `approved` mit `request_failed`.
- Ein Titel, den nur Jellyfin kennt (mit Kennung), wird als Titel angelegt und ist `complete`
  oder `available`.
- Titel werden nie gelöscht, nur auf `removed` gesetzt.
- Eine hängende Einfuhr (`import_blocked`) ist ein Problem am Titel, aber kein eigenes Ereignis.
  Das Melden von Problemen gehört zu FP-12.
- `sync.now` wartet 3 Sekunden auf weitere Webhooks; höchstens zehn einzelne Titel je Dienst und
  Lauf.
- „Jetzt abgleichen“ für einen Titel liest den Titel selbst, Queue, Verlauf, beide Clients,
  neueste Anfragen und Neuestes in Jellyfin, nicht die ganze Bibliothek.
- Bildserver: image.tmdb.org, artworks.thetvdb.com, thetvdb.com, www.thetvdb.com,
  assets.fanart.tv; 10 MB; neuer Versuch nach einer Stunde; Browser-Cache ein Tag (Platzhalter
  fünf Minuten).
- Listen höchstens 200 Einträge je Seite, Vorgabe 50.
- Steht im Verlauf von Radarr oder Sonarr ein neuer Import, liest der Abgleich den Film oder die
  Serie sofort neu (wie nach einem Webhook). Sonst zählte die Spur bis zum nächsten vollen Lesen
  (alle 30 Minuten) die alten Dateien, während Jellyfin die neuen Folgen schon zeigt.

## Für den Probebetrieb offen

- Ob die Abstände bei einer echten Bibliothek passen (Dauer von `sync.slow`, Last auf Jellyfin beim
  Lesen aller Folgen).
- Ob Radarrs und Sonarrs Verlauf die Kennung des Downloads bei Import und Fehler immer
  mitliefert (sonst kann ein Ereignis zweimal kommen, einmal je Eintrag im Verlauf).
- Ob Seerr `updatedAt` bei jeder Änderung einer Anfrage setzt; der schnelle Blick liest nur bis
  zur zuletzt gesehenen Zeit, der volle Blick stündlich fängt den Rest.
- Ob die Kategorien, die echte Radarr und Sonarr für SABnzbd und qBittorrent melden, stimmen,
  oder ob die Option `categories` der Verbindungen gesetzt werden muss.
- Wie oft Bazarr Untertitel nachlädt und ob 15 Minuten dafür reichen.
- Ob die Webhooks von Radarr, Sonarr, Seerr und Jellyfin ankommen und wie viele bei
  einem Staffelpaket kommen (Protokoll von `sync.now`).
- Ob Filmarr auf YAMS image.tmdb.org erreicht (sonst nur Platzhalter) und wie groß
  `/config/posters` bei einer großen Bibliothek wird.
- Ob Sonarr die Folgen einer großen Serie schnell genug für die Seite eines Titels liefert.
- Ohne Webhooks merkt Filmarr erst beim Greifen eines Releases oder beim nächsten vollen Lesen
  (alle 30 Minuten), dass Radarr oder Sonarr einen angefragten Titel angelegt haben. Bis dahin
  steht er auf „freigegeben“ statt „gesucht“. Mit den Webhooks sollte es sofort gehen.
- Ob Jellyfin Folgen bei einem Scan kurz verliert (zum Beispiel, wenn ein Laufwerk fehlt). Dann
  meldet Filmarr sie beim Wiederauftauchen ein zweites Mal als neu, auch an Hermes.
