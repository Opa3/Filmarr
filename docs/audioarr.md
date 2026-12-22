# AudioARR: die Schwester-App für Hörbücher

[AudioARR](https://github.com/Opa3/AudioARR) steuert Hörbücher (Prowlarr, qBittorrent,
Audiobookshelf) so, wie Filmarr Filme und Serien steuert. Die beiden Apps laufen getrennt und
haben getrennte Datenbanken. Damit sie voneinander wissen, bekommt jede die Adresse und den
API-Key der anderen. Filmarr **liest** nur aus AudioARR und ändert dort nichts.

AudioARR ist kein Dienst des Stacks von Filmarr: Es hat keine Verbindung in der Liste der
Dienste ([verbindungen.md](verbindungen.md)), keinen Abgleich und keine Webhooks, nur einen
Abschnitt der Einstellungen.

## Verbindung einrichten

1. In AudioARR den API-Key anlegen: Einstellungen → Anmeldung → API-Key.
2. In Filmarr unter Einstellungen → Verbindungen, unterhalb der Karten der Dienste, den Kasten
   „AudioARR“ ausfüllen:
   - **Adresse**: so erreicht Filmarr AudioARR, zum Beispiel `http://audioarr:8585` im selben
     Docker-Netz.
   - **API-Key**: der Key aus Schritt 1.
   - **Öffentliche Adresse**: so öffnest du AudioARR im Browser (zum Beispiel
     `https://audiobooks.example.com`). Links aus Filmarr führen dorthin. Leer: die Adresse
     oben.
3. „Verbindung testen“ zeigt die Version von AudioARR, auch mit Werten, die noch nicht
   gespeichert sind. Wer nichts einträgt, merkt nichts davon: Filmarr arbeitet dann wie bisher.

Was die Verbindung schon nutzt: die [Gesamtübersicht](gesamtuebersicht.md), eine Seite mit dem,
was in beiden Apps hängt, lädt und neu ist. Und [Einstellungen von AudioARR
übernehmen](einstellungen-teilen.md): KI-Zugang, Benachrichtigungswege und Download-Dienste
trägst du nur einmal ein.

## Für andere Bereiche

- Abschnitt der Einstellungen: `audioarr` (`url`, `api_key`, `public_url`; `configured()` sagt,
  ob Adresse und Key da sind, `link_url` ist die Basis für Links, ohne Schrägstrich am Ende).
  Der Key erscheint in der API nur als `api_key_set`.
- Client: `filmarr.integrations.companion.audioarr.AudioarrClient`, geholt mit
  `get_companions(context).audioarr()` aus `filmarr/connections.py`. Das liefert `None`, solange
  Adresse oder Key fehlen: für Dinge, die nur etwas hinzufügen und ohne AudioARR still
  verschwinden sollen. Immer `async with` benutzen.
- `get_json(path, params)` und `get_bytes(path, params)` lesen nur Pfade unter `/api/`.
  Fehler sind `IntegrationUnavailableError` (nicht erreichbar, Zeitüberschreitung, 5xx),
  `IntegrationAuthError` (401/403: Key falsch) und `IntegrationResponseError` (alles andere,
  auch eine Weiterleitung, die nicht verfolgt wird).
- `client.link("/app/books/<asin>")` baut einen Link für den Browser aus der öffentlichen
  Adresse.
- Tests: `tests/companion/fake_audioarr.py` spielt AudioARR (401 ohne Key, Status, frei
  belegbare Pfade); `get_companions(context).use_audioarr_transport(fake.transport)` reicht es
  durch.
- Bücher und Verfilmungen ([buchvorlagen.md](buchvorlagen.md)): Filmarr fragt AudioARR mit
  `get_json("/api/v1/links/audiobook", …)` nach dem Hörbuch zu einem Buch, AudioARR fragt Filmarr
  mit `GET /api/v1/links/titles` nach den Filmen und Serien eines Buchs.
- Vorschläge aus beiden Welten ([vorschlaege-gemeinsam.md](vorschlaege-gemeinsam.md)): Filmarr
  fragt AudioARR mit `client.taste(login)` (`GET /api/v1/companion/taste`) nach den Hörbüchern einer
  Person und gibt sie der KI mit; AudioARR fragt umgekehrt Filmarr nach Filmen und Serien.

## Von Claude gewählt

Diese Lösungen waren nicht vorgegeben und sind änderbar:

- AudioARR ist ein Abschnitt der Einstellungen und kein neuer Dienst-Typ (`ServiceKind`):
  Sonst müssten Abgleich, Demo-Welt, Webhooks, Systemseite und Hermes ihn kennen.
- Der Kasten sitzt auf der Seite der Verbindungen, unter den Karten der Dienste.
- Gelesen wird nur mit dem API-Key, nicht mit einer Anmeldung als Person.
