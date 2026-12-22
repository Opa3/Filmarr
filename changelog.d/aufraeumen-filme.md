### Geändert

- **Aufräumen** und **Nicht mehr angeschaut** prüfen jetzt auch Filme und Serien, die nur in Jellyfin liegen. Löschen lassen sie sich nur in Jellyfin; die Zeile führt dorthin. Bei Filmen zählt für „seit wann da“ auch das Datum aus Jellyfin. Die Größen kommen mit dem nächsten vollen Abgleich der Mediathek.

### Behoben

- Ein Film, der lange in Radarr stand und erst vor Kurzem geladen wurde, gilt nicht mehr als alt: Es zählt, seit wann die Datei da ist.
- Gab es bei **Aufräumen** keinen Vorschlag, stand dort nur „Keine Vorschläge mit diesen Filtern“. Jetzt sagt die Seite, wie viele Filme oder Serien geprüft wurden und warum keiner passt.
