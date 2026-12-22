# Prowlarr

Der Adapter für Prowlarr liest, welche Indexer gerade liefern, welche Prowlarr nach Fehlern
gesperrt hat und warum, wie die Indexer in einem Zeitraum abgeschnitten haben und ob Radarr und
Sonarr noch angebunden sind. Er kann Indexer testen lassen. Gesucht wird über ihn nichts, das
machen Radarr und Sonarr. Er speichert nichts und hat keine eigene Oberfläche.

Code: `backend/src/filmarr/integrations/indexers/`

| Datei         | Inhalt                                                                     |
| ------------- | -------------------------------------------------------------------------- |
| `base.py`     | Die Schnittstelle `IndexerManager` und alle Datentypen. Nur diese Datei darf der Rest von Filmarr importieren. |
| `prowlarr.py` | Prowlarr, gebaut gegen die API von Prowlarr 1.x und 2.x (`/api/v1`, Schlüssel im Header `X-Api-Key`). |

## Benutzen

```python
from filmarr.integrations.indexers.base import IndexerManager
from filmarr.integrations.registry import build_adapter

async with build_adapter(config) as adapter:       # config: Verbindung der Art prowlarr
    prowlarr: IndexerManager = adapter
    blocked = [indexer for indexer in await prowlarr.indexers() if indexer.blocked]
```

`status()` wirft nie und meldet auch, wenn unter der Adresse ein anderer Dienst antwortet (etwa
Lidarr) oder auf eine Anmeldeseite umgeleitet wird. Alle anderen Methoden werfen die Fehler aus
`integrations/base.py`.

## Was der Adapter kann

| Methode               | Was sie liefert                                                          |
| --------------------- | ------------------------------------------------------------------------ |
| `status()`            | Version und Name der Instanz, ob der Schlüssel passt                     |
| `health()`            | Die Meldungen der Systemprüfung von Prowlarr (System → Status)           |
| `indexers()`          | Alle Indexer: Protokoll, öffentlich oder privat, aktiv, Priorität, Sperre bis, erster und letzter Fehler, Grund des letzten Fehlers |
| `stats(since, until)` | Je Indexer: Suchen, RSS-Abfragen, Anmeldungen, geladene Releases, jeweils mit Fehlern, mittlere Antwortzeit |
| `test_indexer(id)`    | Prowlarr testet einen Indexer, wie der Knopf in Prowlarr                  |
| `test_all_indexers()` | Prowlarr testet alle aktiven Indexer                                      |
| `applications()`      | Radarr, Sonarr und andere: Art, Abgleich (`disabled`, `addOnly`, `fullSync`), Adresse, ob Prowlarr sie erreicht |

## Sperren und ihre Gründe

Nach einem Fehler nutzt Prowlarr einen Indexer eine Weile nicht: 1 Minute, dann 5, 15 und 30
Minuten, 1, 3, 6, 12 und 24 Stunden, eine Stufe mehr je Fehler in Folge. Ein erfolgreicher
Abruf oder Test beendet die Reihe.

- `disabled_till` ist nur gesetzt, solange die Sperre läuft; `blocked` sagt dasselbe kürzer.
  `first_failure_at` und `last_failure_at` bleiben, bis Prowlarr einen Erfolg sieht.
- Den Grund schreibt Prowlarr nur in sein Log. Ist ein Indexer gesperrt, liest der Adapter die
  neuesten 100 Warnungen und Fehler und nimmt den neuesten Eintrag, der den Indexer nennt. Passen
  mehrere Namen („Demo“ und „Demo VIP“), gewinnt der längste. Kann er das Log nicht lesen, fehlt
  der Grund, sonst ändert sich nichts.
- `failure_kind` ordnet den Grund ein: `auth` (Zugangsdaten, Cookie oder Key abgelehnt),
  `rate_limit` (Abfragegrenze), `protection` (Cloudflare oder Captcha), `unreachable` (Netz,
  Name, Zeitüberschreitung, Serverfehler) oder `other`. `failure_message` ist Prowlarrs eigener
  Text, Links darin sind auf den Host gekürzt.

## Indexer testen

- `test_indexer` holt den Indexer und schickt ihn so an Prowlarr zurück, wie Prowlarr ihn
  geliefert hat, maskierte Geheimnisse eingeschlossen. Prowlarr nimmt dann die gespeicherten
  Werte. `None` heißt: Es gibt keinen Indexer mit dieser Nummer.
- Ein Test, der etwas findet, antwortet mit HTTP 400 und einer Liste. `integrations/http.py`
  behält davon nur den Status, deshalb liest der Adapter den Inhalt solcher Antworten über einen
  eigenen Event-Hook mit. `ok` ist `False`, sobald Prowlarr einen Fehler nennt; Warnungen allein
  stehen nur in `messages`.
- Ein erfolgreicher Test hebt eine Sperre auf, ein fehlgeschlagener verlängert die nächste.
  Deshalb sollte der Kern nicht in einer Schleife testen.
- Ein Test darf 120 Sekunden dauern, alle zusammen 600 Sekunden, weil Prowlarr dabei die
  Indexer abfragt, einen nach dem anderen.

## Anwendungen

Ob Prowlarr Radarr oder Sonarr erreicht, steht nur in der Systemprüfung
(`ApplicationStatusCheck`, `ApplicationLongTermStatusCheck`). Der Adapter liest die Namen hinter
dem Doppelpunkt der Meldung, das klappt in jeder Sprache der Oberfläche. Eine Meldung ohne Namen
(„All applications are unavailable …“) gilt für alle Anwendungen, die abgeglichen werden.
`base_url` ist die Adresse, unter der Prowlarr die Anwendung erreicht, ohne Benutzername und
Passwort. Darüber kann der Kern sie seinen eigenen Verbindungen zuordnen.

## Was der Adapter nie liest

- Felder mit Geheimnissen: API-Keys, Passkeys, Passwörter, Cookies der Indexer und den API-Key
  der Anwendungen. Prowlarr liefert sie ohnehin maskiert.
- Vollständige Links aus Meldungen und Log. Sie können Schlüssel enthalten und werden auf den
  Host gekürzt; bekannte Geheimnisse maskiert der Adapter zusätzlich.

## Fehler

- Fehlermeldungen nennen den Namen der Verbindung und den Status, nie die Adresse.
- Eine Umleitung (HTTP 3xx) ist eine Anmeldeseite oder ein Proxy vor Prowlarr: „the address
  redirects, check the address and the URL base“.
- Ein Eintrag ohne Nummer fehlt in der Liste. Hat kein Eintrag eine, ist die Antwort ein Fehler
  („unexpected answer“).

## Eigene Entscheidungen

Vorgegeben war dazu nichts. Diese Punkte lassen sich ändern:

- Den Grund einer Sperre aus dem Log lesen, nur wenn etwas gesperrt ist, und in fünf Arten
  einordnen.
- Eigene Typen für die Systemprüfung (`HealthMessage`), obwohl Radarr und Sonarr dieselbe Form
  haben: Jedes Adapter-Paket hat seine Typen in seinem `base.py`.
- Wartezeiten von 120 und 600 Sekunden für die Tests.

## Tests

`backend/tests/integrations/indexers/`: `FakeProwlarr` spielt Prowlarr hinter
`httpx.MockTransport`, die Antworten liegen unter `fixtures/prowlarr/`. Indexer, Adressen und
Schlüssel darin sind erfunden.

## Für den Probebetrieb offen

Der Adapter ist gegen die API-Beschreibung und den Quelltext von Prowlarr gebaut, aber noch nie
gegen eine echte Instanz gelaufen. Beim Probebetrieb zu prüfen:

- Stimmen die Antworten der eingesetzten Version mit den Testdaten überein, vor allem
  `indexer`, `indexerstatus` und `indexerstats`?
- Nimmt Prowlarr einen Test mit den maskierten Feldern an, so wie der Adapter ihn schickt?
- Ist das Log in der Datenbank eingeschaltet, und nennen die Warnungen die Indexer so, wie der
  Adapter es erwartet?
- Erkennt der Adapter die abgemeldeten Anwendungen auch, wenn Prowlarr auf Deutsch eingestellt
  ist?
- Reichen 120 und 600 Sekunden für die Tests?
