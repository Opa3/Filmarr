### Geändert

- **Anmeldung über Keycloak.** Spätestens 7 Tage nach der Anmeldung meldet man sich neu an. So
  wirkt ein in Keycloak entzogener Zugang auch dann, wenn Filmarr ständig offen ist.
- **API-Key.** Sicherungen, Wiederherstellen und die Einstellungen der Anmeldung (Passwort,
  API-Key, Rollen, Keycloak, alle Sitzungen beenden) gehen nur noch nach der Anmeldung in der
  Oberfläche, nicht mehr mit dem API-Key. Prometheus und AudioARR brauchen nichts davon und
  behalten ihren Schlüssel.
- **Anmelde-Bremse.** Aus dem Heimnetz kommt man auch dann noch hinein, wenn von außen viele
  Fehlversuche kommen. IPv6-Adressen zählen je /64-Netz.
- **Anfragen an Filmarr** dürfen höchstens 1 MB groß sein; das Hochladen einer Sicherung ist
  davon ausgenommen.
- **Hermes** löscht höchstens fünf Titel je Stunde. Der Text einer Problemmeldung aus Seerr
  erreicht ihn als Zitat.
- **Hermes-Skill 1.6.0.** Bitte die neue [SKILL.md](docs/hermes/SKILL.md) nach Hermes übernehmen
  und `/reset` schreiben.
- Die Datenbank kann nur noch der Benutzer lesen, unter dem Filmarr läuft.
- `/api/docs` lädt Swagger UI in einer festen Version, und der Browser prüft die Dateien.
- Das Diagramm in der Statistik heißt „Größe der gestarteten Downloads“; es zählt auch die
  fehlgeschlagenen.

### Behoben

- Leser bekommen über die Live-Aktualisierung nur noch, was ihre Seiten brauchen.
- Discord-Nachrichten pingen niemanden an, und Titel oder Meldungstexte können dort keine
  versteckten Links zeigen.
- Ein übergangener Eingriff zu fehlenden Untertiteln kommt wieder, sobald ein weiterer Titel
  dazukommt; ebenso der zu nicht gefundenen Staffeln, wenn später eine andere angefragt wird.
- Serien gelten erst seit der ältesten vorhandenen Folgendatei als vorhanden. Frisch geladene
  Staffeln stehen nicht mehr als lange ungesehen unter „Aufräumen“.
- Hermes sagt, dass beim Ersetzen eines Releases die geladenen Daten gelöscht werden, verspricht
  Rückmeldungen nur, wenn sie eingeschaltet sind, und nennt bei vielen Downloads ihre Zahl.
  Was er zum Abbrechen sagt, stimmt jetzt auch, wenn Löschen erlaubt ist.
- „Nicht mehr angeschaut“ und die Statistik sagen, wenn der Stand aus Jellyfin alt ist oder
  Wiedergaben nicht mitgeschrieben werden.
- Die Wochenübersicht zählt, seit wann eine Ursache besteht, nicht seit wann der Eingriff
  sichtbar ist.
- Englische Benachrichtigungen nennen Eingriffe ohne Titel beim Namen statt „a download“.
- Ein Film, den es digital oder auf Disc schon gibt, steht im Kalender nicht mehr als „Im Kino“.
- Texte zum Jellyfin-Webhook, zum Aufräumen mit seedenden Torrents und zur Gruppe „Verfügbar“.
- Ein Einrichtungscode mit Umlauten gilt als falsch, statt einen Serverfehler zu geben.
