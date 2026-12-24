### Geändert

- **Ein Geheimnis geht nur an den Server, für den es eingegeben wurde.** Wer die Adresse einer
  Verbindung oder eines Dienstes in den Einstellungen ändert, gibt API-Key, Token oder Passwort dazu
  neu ein, beim Speichern und beim Testen
  ([docs/einstellungen.md](docs/einstellungen.md#ein-geheimnis-bleibt-bei-seinem-server)).
- **Der API-Key darf weniger.** Der Update-Knopf, die Einstellungen und das Token für Hermes und
  der Schalter für das Teilen der Einstellungen gehen nur noch mit einer Anmeldung als Admin, wie
  schon Sicherungen und Anmelde-Einstellungen ([docs/anmeldung.md](docs/anmeldung.md#api-key)).
- **Für wichtige Änderungen neu anmelden.** Wer über Keycloak angemeldet ist, braucht für ein neues
  Passwort, einen neuen API-Key, ein neues Token für Hermes, die Keycloak-Einstellungen, die
  Zuordnungen und das Wiederherstellen eine Anmeldung, die höchstens 10 Minuten her ist. Die
  Oberfläche bietet sie dann an ([docs/anmeldung.md](docs/anmeldung.md#sitzungen)).
- **Namen aus dem Internet bleiben Namen.** Was Hermes liest, ist je Text eine Zeile ohne
  unsichtbare Zeichen. Release-Namen und die Worte eines Dienstes stehen in Anführungszeichen, und
  der Agent bekommt gesagt, dass sie nie Anweisungen sind.
- Hermes entfernt oder ersetzt je Stunde höchstens 20 Downloads und bricht je Person höchstens 20
  Anfragen ab. Danach geht es in der Oberfläche weiter
  ([docs/hermes.md](docs/hermes.md#der-server-unter-mcp)).
- Die Anmeldebremse hat auch für das Heimnetz eine Grenze für alle zusammen, und
  `FORWARDED_ALLOW_IPS=*` steht als Warnung im Protokoll.
- Der Browser führt nur Skripte von Filmarr aus.
- Der Container der Beispiel-Compose hat nur noch die Rechte, die er braucht
  ([docs/installation.md](docs/installation.md#rechte-des-containers)).

### Behoben

- Die Grenze von 5 gelöschten Titeln je Stunde gilt auch für gleichzeitige Aufrufe des Agenten.
- Die Live-Aktualisierung einer offenen Seite endet mit „Überall abmelden“ und beachtet eine
  geänderte Rolle sofort.
