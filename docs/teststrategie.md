# Teststrategie

Ziel: Fehler fallen in Tests auf, nicht im Betrieb. Kein Test braucht ein echtes Radarr,
Sonarr, Seerr, Jellyfin oder einen anderen Dienst, und kein Test spricht mit einem.

## Ebenen

| Ebene | Was wird geprüft | Womit | Wo |
| --- | --- | --- | --- |
| Unit | Reine Logik | `pytest`, `vitest` | `backend/tests/`, `frontend/src/**/*.spec.ts` |
| API | Endpunkte samt Datenbank, gegen die echte Anwendung im selben Prozess | `pytest` mit `httpx.ASGITransport`, frische SQLite-Datei pro Test | `backend/tests/` |
| Integration | Adapter gegen nachgebildete Antworten der Dienste, einschließlich Fehlerfällen (nicht erreichbar, 401, kaputte Antwort) | `httpx.MockTransport`, Antworten als bereinigte JSON-Dateien | `backend/tests/integrations/` |
| Migrationen | Ein einziges Ende, Modelle und Migrationen stimmen überein, zurück und wieder vor | `pytest` | `backend/tests/test_migrations.py` |
| Schutz der API | Jede Route unter `/api` lehnt ohne Anmeldung ab, außer den wenigen, die die Anmeldeseite braucht. Der Test geht alle Routen der Anwendung durch, auch die, die später dazukommen | `pytest` | `backend/tests/test_api_protection.py` |
| Modulgrenzen | `core` ohne FastAPI und HTTP, Adapter ohne Datenbank und ohne den Rest von Filmarr, Adapter werden nur an einer Stelle gebaut ([architektur.md](architektur.md)) | `pytest`, liest die Importe | `backend/tests/test_architecture.py` |
| Selbst-Anmeldung | Eine neue Datei in `api/v1/`, `jobs/handlers/`, `core/settings/sections/` oder am Ort eines Adapters läuft, ohne dass eine gemeinsame Datei geändert wurde | `pytest` mit der Fixture `drop_in` | `backend/tests/test_self_registration.py`, `integrations/test_registry.py` |
| Durchgehend | Der ganze Weg einer Anfrage: Hermes fragt über `/mcp` an, Seerr gibt frei, Radarr oder Sonarr greift, SABnzbd lädt, Import, Ankunft in Jellyfin, Rückmeldung an Hermes; dazu Download fehlgeschlagen und Import hängt. Echter Abgleich und echter Versand, die Dienste aus der Demo-Welt, die Uhr des Tests | `pytest`, MCP-Client, nachgebauter Hermes | `backend/tests/test_end_to_end.py` |
| Container | Image startet, wird gesund, läuft nicht als root, Oberfläche wird ausgeliefert, API lehnt ohne Anmeldung ab, erster Start mit dem Code aus dem Log, Sicherung, Neustart, Dateien gehören `PUID:PGID`, fährt sauber herunter | `scripts/smoke-test.sh` | CI |
| Werkzeuge | Schnipsel für das Änderungsprotokoll | `unittest` | `scripts/test_changelog.py` |
| Probebetrieb | Läufe gegen die echten Dienste auf YAMS | von Hand nach [probebetrieb.md](probebetrieb.md) und [abnahme.md](abnahme.md), Abschnitt „Für den Probebetrieb offen“ in jeder Doku | – |

## Regeln

- Jeder behobene Fehler bekommt einen Test, der ohne die Korrektur fehlschlägt.
- Testdaten aus echten Diensten (API-Antworten) sind ausdrücklich erwünscht, werden aber vorher
  bereinigt: keine API-Keys, Tokens, Benutzernamen oder internen Adressen.
- Jeder Adapter prüft mindestens: Dienst antwortet richtig, Dienst nicht erreichbar, falsche
  Zugangsdaten, unerwartete Antwort.
- Tests sind schnell. Die CI läuft auf GitHubs Runnern ([ci.md](ci.md)); ein Test, der länger
  als wenige Sekunden braucht, braucht einen guten Grund.
- Jede Stelle, an der sich Module selbst anmelden, hat einen Test, der zeigt: Ein neues Modul
  läuft, ohne dass eine gemeinsame Datei geändert wurde.
- Zugangsdaten in Tests sind erfunden und als solche erkennbar (`radarr-api-key-0123456789`,
  Konten wie `mara@example.test`). Wo es um Geheimnisse geht, prüft der Test auch, dass sie
  weder in einer Antwort noch im Log stehen.
- Tests warten nie mit festen Pausen. Die Hilfen dafür und die Fixtures stehen in
  [entwicklung.md](entwicklung.md#tests-schreiben).
- Was erst gegen die echten Dienste auffallen kann, steht in der Doku des Bereichs unter „Für
  den Probebetrieb offen“.
