### Neu

- **Löschen und neu suchen.** Hat jemand in Seerr ein Problem mit einem Film oder einer Folge
  gemeldet, löscht dieser Knopf unter „Eingriffe“ die kaputte Datei, sperrt ihr Release und
  lässt Radarr oder Sonarr ein anderes suchen. Vorher steht dort, welche Datei gelöscht und
  welches Release gesperrt wird.
- **Sperrliste.** Die Seite „Aktivität“ zeigt Admins, welche Releases Radarr und Sonarr nicht
  mehr laden, seit wann und warum. „Freigeben“ nimmt ein Release wieder herunter.
- **Hermes** kann ein in Seerr gemeldetes Problem beantworten und als erledigt melden, wenn
  Eingriffe über den Agenten erlaubt sind (Werkzeuge `answer_report` und `resolve_report`).

### Behoben

- Bei einem gemeldeten Problem stand „Neu suchen“ auch dann, wenn die Datei noch da war. Radarr
  und Sonarr luden daraufhin nichts, weil sie die vorhandene Datei für gut hielten.
