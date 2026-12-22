### Neu

- **Problemmeldungen aus Seerr.** Was in Seerr über „Problem melden“ offen ist, steht jetzt unter
  „Eingriffe“, mit dem Text der Meldung. Von dort lässt sich antworten, als erledigt melden,
  ein anderes Release laden oder Untertitel neu suchen.
- **Neue Folgen, die nicht in Jellyfin ankommen.** Hat Sonarr eine Folge importiert, die Jellyfin
  nach 30 Minuten (einstellbar) nicht zeigt, gibt es dafür jetzt einen Eingriff mit
  „Bibliothek scannen“.

### Geändert

- **Fehlende Untertitel** sind nur noch ein Eingriff mit Zahl und Sprachen statt einer Karte und
  Meldung je Titel. 0 Stunden bei „Untertitel fehlen seit“ schaltet ihn ab.
- **Aufräumen** schlägt nichts vor, was Jellyfin nicht zeigt, und pausiert, wenn „Wiedergaben
  mitschreiben“ aus ist oder der Stand aus Jellyfin zwei Tage alt ist. Die Seite sagt, warum.
- Vor „Sperren und neu suchen“ und „Anderes Release laden“ steht jetzt, dass die geladenen
  Dateien gelöscht werden. „Trotzdem importieren“ nennt die Dateien, die dabei ersetzt werden.

### Behoben

- Kinofilme, die Radarr noch gar nicht sucht, standen als „Gesucht“ und „Nichts gefunden“ da.
  Jetzt sind sie angekündigt, bis Radarr sie sucht.
- Fand sich für eine angefragte Staffel nichts, gab es keinen Eingriff, sobald die Serie schon
  andere Folgen hatte.
- Gelöschte Titel mit alter Anfrage blieben „Freigegeben“.
- Die Kachel „In Jellyfin“ auf der Übersicht zählt jetzt, was die Liste dahinter zeigt.
- Auf der Titelseite steht, an welchem Schritt ein Titel wartet, statt „läuft“; die Systemseite
  und der Verlauf nennen Aufgaben und Aktionen beim Namen.
