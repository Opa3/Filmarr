# Überblick: die Seiten für Filme, Serien, Anfragen und Downloads

Die Seiten, auf denen ein Admin sieht, was in den Diensten passiert (FP-12). Sie lesen nur
Filmarrs eigene Abschrift über die API des Abgleichs ([abgleich.md](abgleich.md#lesen-api-und-abfragen)),
nie einen Dienst direkt. Ausnahme sind die Folgen einer Serie, die Sonarr auf Nachfrage liefert.
Code: `frontend/src/routes/+page.svelte` (Übersicht), `frontend/src/routes/titles/`,
`frontend/src/routes/requests/`, `frontend/src/routes/activity/`, die Bausteine in
`frontend/src/lib/titles/`, `lib/requests/`, `lib/activity/`, `lib/overview/`, API-Aufrufe in
`frontend/src/lib/api/` (`titles.ts`, `requests.ts`, `activity.ts`, `overview.ts`). Freigeben
und Ablehnen: `backend/src/filmarr/api/v1/request_decisions.py`, die Arbeit dahinter (auch für
die Eingriffe und Hermes) in `backend/src/filmarr/core/requests/decide.py`.

## Übersicht (`/`)

- Oben der Stand der Dienste in einer Zeile (FP-04, unverändert).
- Vier Zahlen, jede führt auf ihre Seite: warten auf Freigabe (`/requests?only=waiting`),
  Downloads (`/activity`), hängen (`/titles?show=problem`), in Jellyfin (`/titles?show=there`).
- Klappt der Abgleich mit einer Quelle nicht (`failures` > 0), steht darunter, welche und wie oft
  in Folge, mit dem letzten Fehler.
- **Lädt gerade:** die ersten fünf Downloads kurz (Titel, Stand, Geschwindigkeit, Fortschritt).
- **Wartet auf Freigabe:** die fünf neuesten wartenden Anfragen, direkt zu entscheiden.
- **Hängt:** die fünf zuletzt hängen gebliebenen Titel.
- **Zuletzt angekommen:** die letzten sechs Titel, die in Jellyfin angekommen sind, jeder einmal.
- Ohne Verbindung bleibt der Hinweis auf die Einstellungen.

## Anfragen (`/requests`)

- Alle Anfragen aus Seerr, die neuesten zuerst, mit Titel, Staffeln, 4K, Person, Zeit, wer
  entschieden hat und dem Stand der Anfrage. Ist eine Anfrage freigegeben, steht daneben, wo ihr
  Titel steht (etwa „Lädt“ mit Fortschritt).
- Filter „Stand“ (in der Adresse `?only=…`) und Art; ein Klick auf eine Person zeigt nur ihre
  Anfragen (`?person=…`).

| Filter | Anfragen |
| --- | --- |
| Wartet | Stand `pending` |
| In Arbeit | `approved`, Titel noch nicht in Jellyfin und ohne Problem |
| Da | nicht abgelehnt, und `completed` oder Titel in Jellyfin |
| Problem | `failed`, oder der Titel hängt (nicht abgelehnte) |

- **Freigeben** ist ein Klick. **Ablehnen** fragt nach einem Grund (darf leer bleiben). Seerr
  kennt keinen Grund; er steht in Filmarrs Verlauf.
- Filmarr fragt Seerr mit dem API-Schlüssel der Verbindung, übernimmt Seerrs Antwort sofort in
  die Anfrage, rechnet den Stand des Titels neu und schreibt zwei Einträge: `action.request_approved`
  oder `action.request_declined` mit dem Login als Akteur (was in Filmarr geklickt wurde) und
  `request.approved` oder `request.declined` beim Titel mit dem Login als `decided_by` und dem
  Grund in `data.reason`. Der Abgleich sieht danach in Seerr keinen Wechsel mehr und schreibt
  nichts doppelt.
- Geht es nicht, sagt die Seite warum, statt eines Fehlercodes: Seerrs CSRF-Schutz ist an
  (Seerr lässt dann keine Änderung von außen zu), der API-Schlüssel passt nicht, die Anfrage
  wartet nicht mehr, gibt es nicht mehr, keine Seerr-Verbindung, Seerr nicht erreichbar. Die API
  liefert dafür `detail.code` (`csrf`, `auth`, `refused` mit `reason`, `gone`, `unknown_request`,
  `no_seerr`, `unreachable`).
- Wartende Anfragen lassen sich auch auf der Seite des Titels und auf der Übersicht entscheiden.

## Aktivität (`/activity`)

- **Läuft gerade:** alle Downloads aus SABnzbd und qBittorrent so, wie Radarr und Sonarr sie
  sehen, je Download ein Eintrag (ein Staffelpaket einmal), mit Titel, Stand, Fortschritt, Größe,
  Geschwindigkeit, Restzeit, Client, Indexer, Qualität, Release und den Meldungen. Oben die
  Geschwindigkeit aller laufenden zusammen. Downloads in den Clients, die zu keinem Titel gehören,
  stehen als Zahl darunter.
- **Verlauf:** was mit Filmen und Serien passiert ist, das Neueste zuerst, je Eintrag mit Link
  zum Titel. Filter (`?show=…`): alles, Anfragen, Downloads, Angekommen, Bibliothek; „Ältere
  zeigen“ holt jeweils 50 weitere.
- **Sperrliste** (nur Admins): die Releases, die Radarr und Sonarr nicht mehr laden, mit
  „Freigeben“ ([eingriffe.md](eingriffe.md#sperrliste)).
- Eingreifen (neu suchen, entfernen, Import anstoßen) gehört zu FP-14.

## Live-Aktualisierung

Übersicht, Anfragen, Aktivität und die Seite eines Titels zeigen Neues, ohne dass jemand neu lädt.
Der Browser hält dafür eine Verbindung zu `GET /api/v1/live` offen (Server-Sent Events, eine je
Tab, nur solange eine dieser Seiten offen ist; Code `backend/src/filmarr/core/live.py`,
`api/v1/live.py`, `frontend/src/lib/live/live.ts`).

| Ereignis | Bedeutet | `data` |
| --- | --- | --- |
| `history` | ein neuer Eintrag im Verlauf, mit seiner ID als Event-ID | ID, Zeit, Typ, Akteur, Text, Details, Verbindung, Titel |
| `sync` | Quellen des Abgleichs sind gelaufen; Fortschritt in der Queue ändert sich ohne Ereignis | `{"sources": ["radarr.queue", …]}` |
| `reset` | zu viel verpasst, alles neu laden | `{}` |

- Filmarr schaut dafür jede Sekunde in die Tabelle `events` und in `sync_states.last_run_at`,
  aber nur, solange jemand zuhört.
- Reißt die Verbindung ab, verbindet der Browser nach drei Sekunden neu und schickt
  `Last-Event-ID`; Filmarr schickt dann die verpassten Einträge (höchstens 200, sonst `reset`).
  Alle 15 Sekunden kommt eine Kommentarzeile, damit kein Proxy die Verbindung schließt;
  `X-Accel-Buffering: no` hält nginx vom Puffern ab.
- Was neu lädt: die Übersicht bei Ereignissen von Titeln und Entscheidungen und bei jedem Lauf
  der Queues und Download-Clients; die Aktivität ihre Downloads bei Läufen der Queues, ihren
  Verlauf bei passenden Ereignissen; die Anfragen bei `request.*` und `action.request_*`; die
  Seite eines Titels bei jedem Ereignis dieses Titels und, solange er lädt, bei Läufen der
  Queues. Mehrere Signale kurz hintereinander laden einmal (nach 0,3 Sekunden).
- Die Liste „Filme & Serien“ lädt nicht von selbst neu, damit sie beim Blättern nicht springt.

## Als App auf dem Handy

`frontend/static/manifest.webmanifest` mit Name, Farben aus „Graphit“ (dunkel) und Symbolen
(`static/icons/`: 192 und 512 Pixel, ein „maskable“ mit Rand für Android, `apple-touch-icon`
mit 180 Pixeln), eingebunden in `src/app.html`. Damit lässt sich Filmarr zum Home-Bildschirm
hinzufügen und öffnet als eigene App; auf dem iPhone ist das die Voraussetzung für Web-Push
(siehe [benachrichtigungen.md](benachrichtigungen.md)). Der Service Worker bleibt nur für Push
da und speichert nichts zwischen.

## Filme & Serien (`/titles`)

- Alle Titel als Poster-Kacheln (2:3) oder als Liste, umschaltbar. Die Wahl gilt für den Browser
  (`filmarr.titles.view`).
- Suche nach Name oder Originaltitel, Art (alle, Filme, Serien), Stand und Reihenfolge. Die
  Filter stehen in der Adresse (`?q=…&kind=…&show=…&sort=…`), so zeigen Zurück und Neuladen
  dieselbe Liste.
- Die Filter „Stand“ fassen die Wörter des Abgleichs zusammen:

| Filter | Stände |
| --- | --- |
| Wartet | `requested`, `approved`, `wanted`, `upcoming` |
| Lädt | `downloading`, `importing`, `imported` |
| Da | `partial`, `available`, `complete` |
| Mit Problem | jeder Titel mit `problem` |
| Abgelehnt oder ruht | `declined`, `unmonitored` |
| Entfernt | `removed` (sonst nie gezeigt) |

- Die Liste lädt 48 Titel auf einmal, „Weitere laden“ holt die nächsten.

## Stand eines Titels in einem Wort

Ein Titel trägt ein Etikett mit Punkt (`TitleBadge`). Hängt er, steht dort das Problem statt des
Stands. Die Wörter stehen in `lib/i18n/messages/titles.*.ts`, die Farben in `lib/titles/status.ts`:

| Stand | Wort | Punkt |
| --- | --- | --- |
| `requested` | Wartet auf Freigabe | gelb (wartet auf einen Menschen) |
| `declined` | Abgelehnt | grau |
| `approved` | Freigegeben | blau (ein Dienst arbeitet) |
| `wanted` | Gesucht | blau |
| `unmonitored` | Nicht überwacht | grau |
| `upcoming` | Angekündigt (auch: läuft im Kino, Radarr sucht noch nicht) | grau |
| `downloading` | Lädt | blau |
| `importing` | Wird importiert | blau |
| `imported` | Importiert | blau |
| `partial` | Teilweise da | blau |
| `available` | Verfügbar | grün |
| `complete` | Vollständig | grün |
| `removed` | Entfernt | grau |

| Problem | Wort | Punkt |
| --- | --- | --- |
| `request_failed` | Anfrage fehlgeschlagen | rot |
| `import_blocked` | Import hängt | gelb |
| `queue_warning` | Warnung beim Download | gelb |
| `download_failed` | Download fehlgeschlagen | rot |
| `stalled` | Download stockt | rot |

## Seite eines Titels (`/titles/<id>`)

- Kopf: Poster, Name, Jahr, Art, Originaltitel, Stand mit den Worten des Dienstes zum Problem,
  Fortschritt, solange es lädt, Links in die Dienste und „Jetzt abgleichen“ (fragt die Dienste
  sofort, die Seite lädt nach sechs Sekunden neu).
- **Spur:** die sieben Schritte von der Anfrage bis zu den Untertiteln mit Zustand und Zeit, bei
  Serien mit Folgen („13 von 19“). Hängt der Titel, steht der laufende Schritt in der Farbe des
  Problems und heißt „Hängt“.
- **Download:** jeder Download aus der Queue von Radarr oder Sonarr mit Stand, Fortschritt,
  Größe, Geschwindigkeit, Restzeit, Client, Indexer, Qualität, Release und den Meldungen von
  Radarr oder Sonarr (etwa warum ein Import wartet).
- **Staffeln** (Serien): je Staffel Stand, Folgen, Folgen in Jellyfin, im Download und ohne
  Untertitel, nächste Folge. Ein Klick auf eine Staffel holt ihre Folgen in diesem Moment bei
  Sonarr.
- **Verlauf:** die Ereignisse des Titels, das Neueste zuerst. Die Sätze baut die Oberfläche aus
  `event_type` und `data`, damit sie auch auf Englisch stimmen; Release, Qualität und Gründe
  stehen in den Worten der Dienste darunter.
- **Anfragen in Seerr** und **In Radarr/Sonarr** (überwacht, Profil, Qualität, Größe, Datum).

### Links in die Dienste

Die Adresse eines Dienstes ist `link_url` seiner Verbindung (öffentliche Adresse, sonst die, über
die Filmarr ihn erreicht). Die Wege sind die der Weboberflächen:

| Dienst | Weg |
| --- | --- |
| Seerr | `/movie/<TMDB>` oder `/tv/<TMDB>` |
| Radarr | `/movie/<TMDB>` |
| Sonarr | `/series/<titleSlug>`; den Namen vergibt Sonarr selbst, Filmarr merkt ihn sich beim Abgleich (`title_instances.slug`, Migration `0006`) |
| Jellyfin | `jellyfin_url` des Titels aus dem Abgleich |

## Von Claude gewählt

- Die Wörter und Farben der Stände und Probleme oben, die Zusammenfassung zu sechs Filtern und
  dass „Import hängt“ und „Warnung“ gelb (wartet auf einen Menschen) statt rot sind.
- 48 Titel je Seite, Kacheln als Vorgabe, Name A bis Z als Vorgabe, alle anderen Reihenfolgen
  das Neueste zuerst.
- Folgen einer Serie erst auf Klick, je Staffel, damit die Seite nicht auf Sonarr wartet.
- „Jetzt abgleichen“ lädt die Seite nach sechs Sekunden neu (der Job wartet drei Sekunden auf
  weitere Anstöße).
- Die vier Zahlen und vier Karten der Übersicht, je fünf Einträge, sechs angekommene Titel.
- Die Filter der Anfragen (wartet, in Arbeit, da, Problem), und dass „In Arbeit“ hängende Titel
  nicht zeigt (die stehen unter „Problem“).
- Freigeben ohne Rückfrage, Ablehnen mit Grund in einem zweiten Schritt; der Grund bleibt in
  Filmarr, weil Seerr keinen kennt.
- Dass eine Entscheidung auf der Seite sofort in Filmarrs Abschrift landet und den Schritt beim
  Titel selbst schreibt, mit der Person, die geklickt hat (statt des Besitzers des API-Schlüssels,
  den Seerr nennt).
- Der Verlauf der Aktivität in vier Gruppen und 50 Einträge je Schritt.
- Live: eine Sekunde zwischen zwei Blicken in die Datenbank, Läufe des Abgleichs als eigenes
  Signal, „Filme & Serien“ ohne Live.
- Die Symbole der App: das Zeichen aus der Seitenleiste hell auf dem dunklen Grund von
  „Graphit“, für beide Farbschemata dasselbe.

## Für den Probebetrieb offen

- Ob die Links in Seerr, Radarr und Sonarr bei echten Diensten auf die richtige Seite führen
  (gebaut nach den Wegen der aktuellen Weboberflächen, nicht gegen die echten Dienste getestet).
- Wie die Kacheln mit echten Postern wirken; die Demo-Welt hat nur Platzhalter.
- Wie schnell die Liste bei einer großen Bibliothek lädt und ob 48 je Seite passen.
- Freigeben und Ablehnen gegen ein echtes Seerr: die Demo-Welt entscheidet nichts (die Seite meldet
  dort „nicht erreichbar“). Ist Seerrs CSRF-Schutz an, geht beides nur in Seerr selbst.
- Ob die Zahlen der Übersicht zu dem passen, was man beim Öffnen wissen will.
- Ob die Live-Verbindung durch einen Reverse-Proxy durchkommt (dann kommen Fortschritt und neue
  Einträge ohne Neuladen) und wie das Symbol auf dem Handy aussieht.
