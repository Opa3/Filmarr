# Update-Hinweis: Filmarr sagt, wenn eine neue Version da ist

Filmarr fragt GitHub, ob es ein neueres Release gibt als das, das gerade läuft. Gibt es eins,
steht oben in der Leiste „Update 0.11.0“, und auf der Systemseite zeigt die Karte **Updates**:

- die neue Version und seit wann es sie gibt,
- **die Zeile für den Compose-Eintrag** (`image: ghcr.io/opa3/filmarr:0.11.0`) und den Befehl
  `yams start filmarr`, jeweils mit „Kopieren“,
- **was neu ist**: die Beschreibung jedes Releases seit der laufenden Version (bis zu zehn,
  das neueste aufgeklappt), so wie sie auf GitHub steht, mit Link dorthin.

Filmarr **installiert nichts von selbst**. Die neue Version kommt über den Compose-Eintrag
([betrieb.md](betrieb.md#image-und-versionen)); die Karte nimmt das Suchen, Abtippen und Nachlesen
ab. Mit `arr` auf dem Server gibt es statt der Zeile einen
[Knopf](#per-knopf-installieren-mit-arr). Der Hinweis ist nur für Admins sichtbar.
Steht im Eintrag [`latest`](betrieb.md#latest-statt-fester-version), bleibt die Zeile, wie sie
ist, und `docker compose pull` holt die neue Version.

## Einschalten

Der Hinweis ist **aus**, bis man ihn einschaltet. Ein Token ist dafür nicht nötig:

1. In Filmarr unter Einstellungen → Verbindungen, ganz unten, den Kasten „Update-Hinweis“:
   **Auf neue Versionen hinweisen** einschalten, **Verbindung testen** (nennt die neueste
   Version), speichern. Filmarr fragt ohne Token; GitHub erlaubt dann 60 Anfragen pro Stunde
   und Adresse, Filmarr braucht eine alle sechs.
2. Nur wenn das Repository privat ist oder GitHub Anfragen ohne Token begrenzt: auf GitHub unter
   Settings → Developer settings → **Fine-grained tokens** ein Token anlegen (Repository access
   nur auf `Opa3/Filmarr`, Repository permissions **Contents: Read-only**, Metadata kommt von
   selbst dazu) und im selben Kasten eintragen. Ein Token mit `read:packages`, wie es Docker für
   ein privates Image braucht, reicht dafür nicht.

Ein eingetragenes Token liegt verschlüsselt in `/config` wie alle anderen Zugangsdaten, wird nie
angezeigt und geht nur an `api.github.com`.

## Per Knopf installieren (mit arr)

Läuft Filmarr in einer Installation von [arr](https://github.com/Opa3/arr), kann die Karte die neue
Version auch **installieren**: „Jetzt aktualisieren“, noch einmal bestätigen, zusehen. Einschalten,
einmal auf dem Server (kennt `arr` den Befehl noch nicht, vorher `sudo arr self-update`):

```bash
sudo arr updater on
```

Das schaltet auch den Update-Hinweis ein. Ohne `arr` (YAMS, eigenes Compose) bleibt es bei der Zeile
für den Compose-Eintrag.

Filmarr selbst **bekommt keinen Docker-Zugang**: Es ist oft aus dem Internet erreichbar, und wer
Docker steuert, dem gehört der Server. Es legt nur eine kleine Datei in einen Ordner, „bitte bring
mich auf Version X“. `arr` prüft auf dem Server bei GitHub, ob X veröffentlicht und neuer ist, und
macht den Rest:

1. das Image laden, Filmarr läuft solange weiter,
2. Filmarr anhalten und die Einstellungen samt Datenbank kopieren,
3. die neue Version starten und bis zu fünf Minuten warten, bis sie antwortet,
4. **läuft sie nicht, zurück**: alte Version, Einstellungen von vorher. Die Karte zeigt dann den
   Grund und die letzten Zeilen aus dem Log.

Die Karte zeigt die Schritte. Während Filmarr neu startet, ist es kurz nicht erreichbar; die Seite
wartet und lädt sich danach neu. Man kann sie auch schließen, das Update läuft auf dem Server weiter.

Drücken dürfen nur Admins, die selbst angemeldet sind. Der API-Key darf den Stand lesen, aber kein
Update starten. Wer es angestoßen hat, steht im Verlauf (`system.update`).

| Karte sagt | Was tun |
| --- | --- |
| arr hat sich noch nicht gemeldet | auf dem Server `sudo arr updater`: läuft der Dienst? `sudo arr updater on` legt ihn neu an. „Auftrag zurückziehen“ nimmt die Bitte zurück |
| Das Image dieser Version gibt es noch nicht | direkt nach einem Release baut GitHub es noch; später noch einmal versuchen |
| Das Image ist … fest eingetragen | in `compose.custom.yaml` steht ein eigenes Image; `arr` lässt es in Ruhe |
| Die neue Version stürzte beim Start ab | die alte läuft wieder. Die Meldung aufklappen; das ganze Log liegt auf dem Server unter `/opt/arr/updater/filmarr/` |

## Wie oft Filmarr fragt

- Nur, solange der Hinweis eingeschaltet ist, und nur, wenn ein Admin eine Seite öffnet: ein
  Hintergrundjob läuft nicht.
- Die Antwort gilt **sechs Stunden**, eine fehlgeschlagene Abfrage **fünfzehn Minuten**.
  „Jetzt prüfen“ in der Karte fragt sofort, ebenso ein neues Token.
- Die Antwort steht nur im Arbeitsspeicher: Nach einem Neustart fragt Filmarr beim nächsten
  Seitenaufruf neu.

## Was zählt als neue Version

- Ein Release zählt, wenn es veröffentlicht ist (kein Entwurf, kein Vorab-Release) und sein Tag
  eine einfache Version ist (`v0.11.0`). Verglichen wird nach Zahlen: 0.11.0 ist neuer als 0.10.0.
- Läuft eine Version, die kein Release ist (ein Entwicklungsstand ohne Versionsnummer), vergleicht
  Filmarr nichts und sagt das auch.
- Läuft ein Stand, der neuer ist als jedes Release (ein `main`-Image), gibt es keinen Hinweis.
- Die Beschreibung eines Releases wird als Text gezeigt, nie als HTML: Überschriften, Listen,
  **fett**, `Code` und Links (nur `http` und `https`) werden erkannt, alles andere bleibt, wie es
  geschrieben steht. Sie ist auf 8000 Zeichen gekürzt. Der Link zum Release wird aus Repository
  und Version gebaut, nicht aus der Antwort übernommen.

## Wenn es nicht klappt

Die Karte nennt den Grund, darunter steht GitHubs Antwort:

| Karte sagt | Heißt | Was tun |
| --- | --- | --- |
| GitHub zeigt das Repository nicht | Das Repository ist nicht öffentlich und das Token fehlt oder darf es nicht lesen (GitHub antwortet dann 404) | Token anlegen oder erneuern, „Contents: Read-only“ und genau dieses Repository |
| GitHub hat das Token abgelehnt | 401 oder 403: falsch kopiert, abgelaufen, zurückgezogen | neues Token eintragen |
| GitHub nimmt gerade keine Anfragen an | Limit erreicht (429) | warten oder Token eintragen |
| GitHub ist nicht erreichbar | Netz, DNS oder Proxy des Containers | `api.github.com` muss vom Container aus erreichbar sein |

## Schnittstelle

- `GET /api/v1/system/update[?refresh=true]` (Admin oder API-Key): `status` (`off`, `ok`,
  `needs_token`, `token_rejected`, `rate_limited`, `unreachable`, `invalid`), `current`,
  `update_available`, `latest`, `newer` (neueste zuerst, mit `version`, `name`, `notes`,
  `published_at`, `url`), `image`, `compose_line`, `service`, `checked_at`.
- `GET /api/v1/system/update/install` (Admin oder API-Key): `available` (`arr` nimmt hier Aufträge
  an), `request_id` und `requested_at` (ein Auftrag, den `arr` noch nicht genommen hat), `job` (das
  laufende oder letzte Update: `id`, `old`, `new`, `state`, `step`, `code`, `detail`, `started_at`,
  `finished_at`).
- `POST /api/v1/system/update/install` mit `{"version": "0.11.0"}` (nur angemeldete Admins): 202 mit
  der `request_id`; 409, wenn `arr` hier keine Aufträge annimmt, schon eins läuft oder die Version
  nicht unter `newer` steht. `DELETE` zieht einen Auftrag zurück, solange `arr` ihn nicht hat.
- Zwischen Filmarr und `arr` liegen zwei Ordner: `/arr/inbox` (hier schreibt Filmarr
  `request.json`) und `/arr/status` (nur lesbar, hier schreibt `arr` `status.json`). Das Format steht
  bei `arr` in `docs/entwicklung.md`. `FILMARR_ARR_DIR` verlegt beide für Versuche.
- Einstellungen: Abschnitt `updates` (`enabled`, aus; `github_token`, geheim). Der Test
  (`POST /api/v1/system/update/test`, Antwort wie bei den Verbindungstests) liest die Releases mit den Werten des Formulars und
  nennt die neueste Version; er speichert nichts.
- Code: `backend/src/filmarr/core/updates/` (Suchen und Vergleichen; `installer.py`: der Auftrag),
  `integrations/github/releases.py` (die Abfrage), `api/v1/update.py`, in der Oberfläche `lib/updates/` (Hinweis,
  Darstellung der Beschreibung, Verlauf eines Updates), `lib/system/UpdatesCard.svelte` und
  `UpdateInstall.svelte`.
- AudioARR hat denselben Hinweis, dort für sich selbst (`ghcr.io/opa3/audioarr`). Das Token ist
  je App ein eigenes: es gilt nur für das Repository, für das man es angelegt hat.
