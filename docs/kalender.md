# Kalender: was wann erscheint und ob es schon lädt

Die Seite „Kalender“ unter „Medien“ (FP-17, #85) zeigt, welche Filme und Folgen erscheinen und
wo jeder Eintrag steht: erscheint noch, lädt, ist da. Code: `backend/src/filmarr/api/v1/calendar.py`,
`backend/src/filmarr/core/calendar/` (`read.py` fragt die Dienste, `entries.py` baut die Einträge),
`frontend/src/routes/calendar/`, Bausteine in `frontend/src/lib/calendar/`, API-Aufruf in
`frontend/src/lib/api/calendar.ts`.

## Seite (`/calendar`)

- **Monat**: ein Raster von Montag bis Sonntag mit den Wochen um den Monat. Je Tag höchstens vier
  Einträge, darunter „+N weitere“; ein Klick darauf zeigt die Liste an diesem Tag. Auf dem Handy
  steht statt des Rasters die Liste, weil sieben Spalten dort nicht lesbar sind.
- **Liste**: die Tage des Monats mit Einträgen untereinander, „Heute“ hervorgehoben. Je Eintrag
  Poster, Name (Link auf die Seite des Titels, wenn der Abgleich ihn kennt), bei Filmen die Art
  der Veröffentlichung, bei Folgen Staffel, Folgen, Name und Uhrzeit, der Stand, Fortschritt beim
  Laden und der Link nach Jellyfin, sobald er da ist.
- Oben: Monat zurück und vor, „Heute“, Filme und Serien oder nur eines davon, Monat oder Liste.
  Alles steht in der Adresse (`?view=list&kind=movie&month=2027-01`), so zeigen Zurück und
  Neuladen dasselbe. Ohne Angaben: dieser Monat, beides, Monat.
- Die Seite lädt neu, wenn der Abgleich etwas an einem Titel oder an der Queue sieht (wie die
  Übersicht, siehe [ueberblick.md](ueberblick.md#live-aktualisierung)).
- Antwortet Radarr oder Sonarr nicht, steht das in einer Zeile über dem Kalender; der andere
  Dienst wird trotzdem gezeigt. Ist keiner verbunden, verweist die Seite auf die Verbindungen.

## Einträge und Stände

- **Filme** (Radarr): jede Veröffentlichung ist ein eigener Eintrag: „Kinostart“, „Digital“,
  „Disc“. Ein Film mit Kinostart im Dezember und Digital im Februar steht also zweimal im Kalender.
  Radarr kennt nur den Tag, darum stehen Filme ohne Uhrzeit.
- **Folgen** (Sonarr): die Folgen einer Serie und Staffel, die im selben Moment erscheinen, sind
  ein Eintrag („S02 · F07–F10“ bei einer ganzen Staffel auf einmal). Folgen stehen an dem Tag, an
  dem sie in der Zeitzone des Browsers erscheinen, mit Uhrzeit.
- Gezeigt wird, was Radarr und Sonarr überwachen, wie in ihren eigenen Kalendern.

| Stand | Wort | Punkt | Wann |
| --- | --- | --- | --- |
| `upcoming` | Erscheint | grau | noch nicht erschienen |
| `cinema` | Im Kino | grau | Kinostart war, weder digital noch auf Disc erschienen; es gibt nichts zu laden |
| `missing` | Fehlt | gelb | erschienen (digital, Disc, Folge gelaufen), weder da noch im Download |
| `loading` | Lädt | blau | in der Queue von Radarr oder Sonarr; hängt der Download, steht das Problem des Titels statt „Lädt“ |
| `there` | Da | grün | die Datei ist da |

- Woher der Stand kommt: „Da“ sagt Radarr oder Sonarr in der Antwort zum Kalender selbst (bei
  Filmen zählt auch Filmarrs Abschrift von Radarr, `title_instances.has_file`). „Lädt“ kommt aus
  Filmarrs Abschrift der Queues (`queue_items`, bei Serien je Folge), nicht aus einer zweiten
  Frage an die Dienste. Link, Poster, Fortschritt und Problem kommen vom Titel
  (`titles`, `library_items`).
- Mehrere Folgen in einem Eintrag: „Da“, wenn alle da sind, sonst „Lädt“, wenn eine lädt, sonst
  „Fehlt“, wenn eine erschienen ist und fehlt, sonst „Erscheint“. Sind einige da, steht „3 von 4
  da“ dabei.

## API

`GET /api/v1/calendar?start=…&end=…&kind=movie|series` (nur Admins, wie alles unter `/api`).

- `start` und `end` mit Zeitzone; ohne Zeitzone gilt UTC. `end` gehört nicht mehr dazu.
  Höchstens 93 Tage auf einmal (ein Monat mit den Wochen davor und danach), sonst 422.
- Antwort: `entries` (das Früheste zuerst) und `services` (je gefragtem Dienst `connected`,
  `error`, `asked_at`).
- Ein Eintrag hat `key` (bleibt für denselben Eintrag gleich), `kind`, bei Filmen `date` und
  `release` (`cinema`, `digital`, `physical`), bei Folgen `airs_at`, `season` und `episodes` (je
  Folge Nummer, Name, Stand), dazu `name`, `year`, die IDs von TMDB, TVDB und IMDb, `title_id`,
  `title_status`, `poster`, `state`, `progress`, `problem` und `jellyfin_url`.

## Dienste fragen statt spiegeln

Filmarr hält den Kalender nicht selbst. Die Seite fragt Radarr und Sonarr nach den Tagen, die sie
zeigt (`/api/v3/calendar`), und merkt sich die Antwort kurz (`core/calendar/read.py`):

- 15 Minuten lang wird dieselbe Antwort wieder benutzt, damit die Live-Aktualisierung und das
  Blättern zwischen Monaten nicht jedes Mal fragen.
- Nicht länger, als bis der Abgleich eine Änderung sieht, die der Kalender zeigt: ein Titel kommt
  dazu oder geht, eine Datei wird importiert oder kommt in Jellyfin an (`title.added`,
  `title.removed`, `title.imported`, `title.available`). Dann fragt Filmarr beim nächsten Laden neu.
- Ein Fehler wird eine Minute lang gemeldet, ohne neu zu fragen, damit ein Dienst, der nicht
  antwortet, nicht bei jedem Neuladen wieder gefragt wird.
- Höchstens 24 Antworten bleiben im Speicher (ein Monat und die daneben, für beide Dienste).
- Der Stand der Einträge (lädt, da) kommt bei jedem Laden frisch aus Filmarrs Tabellen.

Warum nicht spiegeln: Der Kalender wären die Folgen aller Serien, Zeilen, die sich selten ändern
und nur auf dieser einen Seite gebraucht werden. Der Abgleich hält je Staffel nur die Zahlen. Ein
Spiegel bräuchte einen eigenen Job, eine Tabelle und eine Migration für etwas, das Radarr und
Sonarr in einer Antwort liefern. Hermes' `whats_coming` fragt aus demselben Grund direkt
([hermes.md](hermes.md#whats_coming)).

## Neu in Jellyfin (Teil von #86)

Geprüft, ob „Zuletzt angekommen“ auf der Übersicht (die letzten sechs Titel, FP-12) reicht oder
ob Jellyfins „Zuletzt hinzugefügt“ (`recently_added()`) Wichtiges zeigt, das nicht über Filmarr
kommt. Ergebnis: es reicht, eine zweite Reihe gibt es nicht.

- Der Abgleich liest Jellyfins Bibliothek (`core/sync/library.py`) und schreibt für jeden Film
  und jede Serie mit einer ID von TMDB, TVDB oder IMDb `title.available`, auch wenn niemand ihn
  über Seerr oder Radarr und Sonarr geholt hat: der Titel wird dann neu angelegt
  (`TitleIndex.resolve`). Was jemand von Hand in die Bibliothek legt, steht also auch unter
  „Zuletzt angekommen“, sobald Jellyfin es erkannt hat.
- Nur Einträge ohne jede ID (Heimvideos, nicht erkannte Dateien) bleiben ohne Titel. Die API
  der Übersicht zählt sie (`unmatched.library`), `GET /api/v1/titles/unmatched` listet sie; als
  „neu“ zu zeigen wären sie ohne Namen aus TMDB auch nicht hilfreich.
- Neue Folgen einer Serie, die schon da ist, kommen ebenfalls als `title.available` (mit
  `new_episodes`), die Serie rückt dann in „Zuletzt angekommen“ nach vorn.

Der zweite Punkt von #86, laufende Wiedergaben, kommt mit der Seite „Wiedergaben“.

## Demo-Welt

Mit `FILMARR_DEMO=1` haben die Filme der Demo Kinostarts, digitale und Disc-Termine in den Wochen
um den Start, und die Serien laufen wöchentlich: Severance mit einer Staffel, deren letzte Folgen
gerade laden, Slow Horses mit einer neuen Staffel in fünf Tagen, Babylon Berlin mit einer Folge
gestern. So zeigt der Kalender jeden Stand. Was in den 30 Tagen nach dem Start der Demo bei
Filmen erscheint, bleibt leer (die Tests von Hermes' `whats_coming` verlassen sich darauf).

## Von Claude gewählt

- Radarr und Sonarr fragen statt spiegeln, mit 15 Minuten Gedächtnis, einer Minute für Fehler,
  24 Antworten und neu fragen nach den vier Ereignissen oben.
- Je Veröffentlichung eines Films ein Eintrag, Folgen je Serie, Staffel und Zeitpunkt
  zusammengefasst.
- Die fünf Stände, ihre Wörter und Farben; „Im Kino“ als eigener Stand, damit ein Film im Kino
  nicht „Fehlt“ heißt; „Fehlt“ gelb, weil dann jemand nachsehen sollte.
- Folgen nach der Zeitzone des Browsers, Filme nach dem Tag, den Radarr nennt.
- Woche ab Montag, vier Einträge je Tag im Raster, auf dem Handy die Liste statt des Rasters.
- Höchstens 93 Tage je Abfrage.
- Keine eigene Reihe „Neu in Jellyfin“ (siehe oben).

## Für den Probebetrieb offen

- Ob ein echtes Radarr für die Filme die drei Termine liefert, oder ob oft nur einer da ist (dann
  steht ein Film nur einmal im Kalender).
- Ob Sonarr `airDateUtc` bei echten Serien richtig setzt, sodass Folgen am richtigen Tag stehen.
- Ob 15 Minuten passen: neu hinzugefügte Folgen eines Titels, den der Abgleich schon kennt,
  erscheinen erst nach Ablauf oder dem nächsten Import.
- Wie lange echte Radarr und Sonarr für einen Monat brauchen (die Seite wartet beim ersten
  Laden darauf).
- Ob ein echtes Jellyfin Einträge ohne ID hat, die man doch als „neu“ sehen will.
