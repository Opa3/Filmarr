### Behoben

- Hörbücher in einer Kategorie von Radarr oder Sonarr erscheinen nicht mehr als „Import hängt“.
  Der Schutz aus 0.4.0 blendete nur Downloads außerhalb dieser Kategorien aus. Lag ein Hörbuch
  selbst in der Kategorie `radarr` (von Hand dorthin gelegt oder früher dort geladen), zeigte
  Filmarr es weiter, und „Download entfernen“ hätte seine Dateien gelöscht. Jetzt sieht Filmarr
  bei qBittorrent in die Dateiliste jedes Torrents, zu dem Radarr oder Sonarr keinen Titel
  kennen: Enthält er nur Audio- oder Buchdateien und kein Video, ist er kein Film und keine
  Serie, und seine Karte verschwindet von allein. Unbekannte Filme und Serien bleiben sichtbar.
  Bei SABnzbd gilt weiter nur die Regel mit den Kategorien.
