# Buchvorlagen

Filmarr zeigt auf der Seite eines Films oder einer Serie, auf welchem Buch sie beruht,
zum Beispiel dass „Dune“ (2021) und „Dune: Part Two“ (2024) beide zum ersten Dune-Buch gehören.
Die Angabe kommt von Wikidata. **Der Schalter ist aus**: Einstellungen → Allgemein → „Bücher zu
Filmen und Serien“. Aus heißt: Filmarr fragt Wikidata nie.

Code: `backend/src/filmarr/integrations/knowledge/` (Schnittstelle `base.py`, Wikidata
`wikidata.py`), `core/books/sources.py` (Merkzettel), API `api/v1/books.py`,
Einstellungs-Abschnitt `book_sources` (`core/settings/sections/books.py`), Karte
`frontend/src/lib/books/BookSources.svelte`. Keine Tabelle, keine Migration.

## Wie Filmarr das Buch findet

1. Die Seite eines Titels fragt `GET /api/v1/titles/{id}/book`. Ist der Schalter aus, antwortet
   die Route `off`, ohne jemanden zu fragen.
2. Filmarr sucht den Titel bei Wikidata über seine Nummer: Filme über die TMDB-Nummer (`P4947`),
   Serien über die TMDB- (`P4983`) oder die TheTVDB-Nummer (`P4835`), beide über die IMDb-Nummer
   (`P345`), je nachdem, welche Filmarr hat.
3. Von dort folgt es „beruht auf“ (`P144`, auch rückwärts über `P4969` „Abgeleitetes Werk“) zu
   einem Werk **mit Autor** (`P50`). Ein Remake eines Films hat keinen Autor und zählt nicht.
4. Je Buch liest es Titel auf Deutsch und Englisch, Autoren, Reihe samt Band (`P179` mit `P1545`)
   und das Jahr der ersten Veröffentlichung (`P577`). Hat das Werk Teile (`P527`), ist es eine
   ganze Reihe oder ein mehrbändiges Werk: dann steht auf der Karte „Beruht auf der ganzen
   Buchreihe“. Mehr als fünf Bücher zeigt Filmarr nicht, die ältesten zuerst.

Die Abfrage geht an `query.wikidata.org` (SPARQL), ohne Anmeldung. Der Aufrufer nennt sich
`Filmarr/<Version>`, ohne Angaben zu einer Person. Gesendet wird nur die Nummer des Titels.

## Merkzettel

Wikidata ändert sich selten, deshalb behält Filmarr die Antworten **im Speicher** (nicht in der
Datenbank): gefunden einen Tag, „kein Buch“ sechs Stunden, „Wikidata antwortet nicht“ fünf
Minuten, höchstens 2000 Titel. Ein Neustart vergisst alles. Es fragt immer nur eine Anfrage
zugleich.

## Was die Karte zeigt

Titel in der Sprache der Seite (der Titel in der anderen Sprache darunter, wenn er sich
unterscheidet), „von <Autor>“ und Jahr, „Band 1 der Reihe …“ und ein Link zu Wikidata. Ohne
Buch, mit ausgeschaltetem Schalter und wenn Wikidata nicht antwortet, bleibt die Karte weg.
Auch Leser sehen sie (`READER_ROUTES`), sie zeigt nichts Persönliches.

## Das Hörbuch dazu

Ist AudioARR eingerichtet (Einstellungen → Verbindungen, [audioarr.md](audioarr.md)), fragt
Filmarr es nach dem Hörbuch zu jedem Buch der Karte: `GET /api/v1/links/audiobook` mit den Titeln
(deutsch und englisch) und den Autoren des Buchs, mit dem API-Key von AudioARR. AudioARR sucht bei
Audible und nimmt nur ein Hörbuch, dessen Titel und Autor passen; Gegenstück dort:
`docs/verfilmungen.md`. Die Karte zeigt dann Titel und Sprecher, „In der Bibliothek“ oder
„Angefragt“ und den Link „In AudioARR öffnen“, der die Seite des Buchs in der Request-App unter der
öffentlichen Adresse von AudioARR öffnet.

- Eine Frage pro Buch, alle zugleich, mit höchstens 5 Sekunden Geduld; bei einem Werk mit mehr als
  sechs Autoren nennt Filmarr die ersten sechs. Ohne AudioARR, ohne
  Hörbuch, bei einem Fehler oder einer AudioARR ohne diese Route bleibt es bei der Karte ohne
  Hörbuch, nichts bricht.
- Für eine ganze Buchreihe fragt Filmarr nicht: Ihr Titel ist der der Reihe, kein Hörbuch heißt so.
- Der Schalter „Bücher zu Filmen und Serien“ gilt auch dafür: Aus heißt, auch AudioARR wird nicht
  gefragt. Die Frage an AudioARR merkt sich Filmarr nicht, AudioARR hat Audible im Speicher.
- Code: `core/books/audiobooks.py`, im Antwort-Feld `audiobook` von `api/v1/books.py`.

## Links für AudioARR

Die andere Richtung baut AudioARR (`docs/verfilmungen.md` dort): Es kennt zu einem Buch die Filme und
Serien und fragt Filmarr, was davon da ist. Dafür gibt es `GET /api/v1/links/titles?tmdb=movie:438631&tmdb=tv:1399`
(höchstens 20 Nummern, nur mit dem API-Key oder als Admin). Pro Nummer, in der gefragten Reihenfolge:

- `known`, `title_id`, `name`, `status`: ob Filmarr den Titel kennt (angefragt, in Radarr oder Sonarr,
  in Jellyfin; gelöschte zählen nicht).
- `available` und `watch_url`: ob es etwas anzusehen gibt (Jellyfin hat den Titel, oder die Dateien
  sind da, bei einer Serie reicht ein Teil der Folgen; auch ein Titel, der gerade neu geladen wird,
  während Jellyfin die alte Datei hat) und die Adresse in Jellyfin, sobald Jellyfin sie gemeldet hat.
  `available` ohne `watch_url` heißt: Jellyfin hat die Dateien noch nicht eingelesen.
- `path`: die Seite in Filmarr (`/titles/12`); AudioARR setzt die Adresse von Filmarr davor.
- `request_url`: die Seite des Titels in Seerr, wo man ihn anfragt; ohne Seerr-Verbindung leer.

Eine Nummer, die Filmarr nicht kennt, ist keine Fehlermeldung, sondern `known: false`. Ein
Schlüssel, der nicht wie `movie:123` oder `tv:123` aussieht, ist ein 422. Code: `api/v1/links.py`,
Tests: `tests/links/`.

## Von Claude gewählt

- Wikidata als Quelle: TMDB selbst kennt kein „beruht auf“. Die Daten sind so gut, wie Wikidata
  gepflegt ist; bei bekannten Romanverfilmungen ist das in der Regel der Fall.
- Standard aus; ein Schalter nur für diese Funktion.
- Keine Tabelle: eine Seite öffnet höchstens eine Abfrage, die Zahl der Titel ist klein.
- Die Demo (`FILMARR_DEMO=1`) fragt Wikidata nicht, sondern kennt nur „Dune“ (`demo/books.py`).

## Für den Probebetrieb offen

Die Abfrage ist gegen Antworten im Standardformat getestet, nicht gegen das echte Wikidata
(aus dem Entwicklungsrechner nicht erreichbar). Beim ersten Versuch auf YAMS prüfen: „Dune“ und
„Dune: Part Two“ zeigen beide den Wüstenplaneten, eine Serie nach einer Buchreihe (zum Beispiel
„Game of Thrones“) zeigt die Reihe.
