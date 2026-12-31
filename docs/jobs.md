# Job-Queue und Zeitplaner

Alles, was länger dauert, wiederkehrt oder fehlschlagen kann (einen Dienst abgleichen,
Verbindungen prüfen, sichern), läuft als gespeicherter Job. Jobs sind Zeilen in der Tabelle
`jobs` und werden von einem Worker im selben Prozess ausgeführt. Es gibt keinen zusätzlichen
Dienst.

Code: `backend/src/filmarr/jobs/` (Queue, Worker, Registrierung), `jobs/handlers/` (die Jobs
selbst, eine Datei pro Bereich).

## Was die Queue zusichert

- **Übersteht Neustarts.** Wartende Jobs bleiben stehen. Jobs, die bei einem Absturz liefen,
  kommen zurück in die Queue. Der abgebrochene Lauf zählt als Versuch, damit ein Job, der den
  Prozess mitreißt, das nicht endlos tut.
- **Sauberes Beenden.** Beim Herunterfahren bekommen laufende Jobs fünf Sekunden Zeit. Was dann
  noch läuft, wird abgebrochen und nach dem Start erneut ausgeführt, ohne einen Versuch zu
  verbrauchen.
- **Wiederholung mit wachsendem Abstand.** Ein fehlgeschlagener Job wird erneut versucht:
  nach 30 Sekunden, dann 1 Minute, 2 Minuten und so weiter, höchstens 1 Stunde, mit etwas
  Zufall. Standard sind 3 Versuche, danach steht der Job auf `failed`.
- **Begrenzung gleichzeitiger Läufe.** Insgesamt laufen höchstens 4 Jobs gleichzeitig. Jede
  Job-Art kann eine eigene Grenze haben, zum Beispiel immer nur ein Abgleich je Dienst.
- **Keine doppelte Arbeit.** Mit `dedupe_key` gibt es pro Schlüssel höchstens einen wartenden
  oder laufenden Job.
- **Wiederkehrende Aufgaben** laufen in einem festen Abstand. Der Rhythmus übersteht
  Neustarts. Verpasste Läufe werden nicht nachgeholt: Nach einer langen Pause läuft die Aufgabe
  einmal.
- **Fehlertexte** werden vor dem Speichern maskiert, bekannte Zugangsdaten stehen nie darin.

## Einen Job anlegen

Eine neue Datei unter `jobs/handlers/` genügt. Jede Datei dort wird beim Start von selbst
geladen und muss `register(registry, context)` anbieten; fehlt die Funktion, startet Filmarr
nicht (lieber kein Start als Jobs, die still nie laufen). Die Art eines Jobs trägt den Präfix
ihres Bereichs (`sync.*`, `connections.*`, `hermes.*`).

```python
# backend/src/filmarr/jobs/handlers/sync.py
from datetime import timedelta

from filmarr.context import AppContext
from filmarr.jobs.registry import JobContext, JobRegistry, JobResult, RetryLater


def register(registry: JobRegistry, context: AppContext) -> None:
    async def sync_radarr(job: JobContext) -> JobResult:
        connection_id = job.payload["connection_id"]
        async with context.session_factory() as session:
            ...
        return {"titles": 12}          # wird am Job gespeichert

    registry.register("sync.radarr", sync_radarr, max_attempts=5, concurrency=1)
    registry.add_recurring("sync.radarr", "sync.radarr", every=timedelta(minutes=5))
```

`context` ist das, was alle Teile der Anwendung teilen (`filmarr/context.py`): `config`,
`session_factory`, `settings_store`, `cipher`, `jobs` und `service(...)` für Dinge, die es nur
einmal geben darf ([entwicklung.md](entwicklung.md#gemeinsame-dienste)).

Einreihen:

```python
jobs: JobQueue = context.jobs                      # in Routen: JobsDep

await jobs.enqueue("sync.radarr", {"connection_id": 7}, dedupe_key="sync.radarr:7")
await jobs.enqueue("connections.check", {"connection_id": 3}, delay=timedelta(minutes=1))

# Zusammen mit einer eigenen Änderung: Der Job existiert genau dann, wenn die Zeile
# gespeichert wurde.
async with context.session_factory() as session:
    session.add(connection)
    await session.flush()
    await jobs.enqueue("connections.check", {"connection_id": connection.id}, session=session)
    await session.commit()
```

Im Handler:

| Ergebnis | Wirkung |
| --- | --- |
| Rückgabe (Dictionary oder `None`) | Job ist `succeeded`, das Ergebnis wird gespeichert |
| `raise RetryLater(timedelta(minutes=1))` | Noch nicht fertig (zum Beispiel ein Download läuft noch). Neuer Lauf nach der Wartezeit, verbraucht keinen Versuch |
| `raise PermanentJobError("...")` | Wiederholen hilft nicht (zum Beispiel abgelehnter API-Key). Sofort `failed` |
| jede andere Ausnahme | Neuer Versuch mit wachsendem Abstand, nach dem letzten Versuch `failed` |

Regeln für Handler:

- Ein Handler muss **wiederholbar** sein: Er kann nach einem Abbruch noch einmal von vorn
  laufen und darf dann nichts doppelt anlegen.
- Die Nutzdaten (`payload`) sind JSON und enthalten nur Kennungen, **nie Zugangsdaten**.
- Einstellungen liest ein Handler bei jedem Lauf neu aus `context.settings_store`, damit eine
  Änderung in der Oberfläche ohne Neustart wirkt.
- Filmarr ruft einen Dienst nie in einer Schleife ohne Pause ab: Abgleiche haben feste
  Abstände (`add_recurring`), und wer warten muss, nimmt `RetryLater`.

## Was von Anfang an läuft

| Aufgabe | Abstand | Zweck |
| --- | --- | --- |
| `connections.check` | alle 2 Minuten | Prüft die Verbindungen, die fällig sind; eine, die nicht geht, seltener ([verbindungen.md](verbindungen.md#überwachung)) |
| `jobs.purge` | täglich | Löscht beendete Jobs nach 30 Tagen |
| `system.backup` | täglich | Sichert Datenbank und Schlüssel, behält die letzten 7 ([betrieb.md](betrieb.md#sicherungen)) |
| `notify.collect` | alle 10 Sekunden | Liest neue Ereignisse und stellt `notify.send` ein, meldet fehlgeschlagene Aufgaben als `job.failed` ([benachrichtigungen.md](benachrichtigungen.md)). Eine Aufgabe, die mit `RetryLater` wiederkommt; der Zeitplan (jede Minute) holt sie nur zurück, wenn sie endet |
| `notify.summary` | alle 5 Minuten | Schreibt die Wochenübersicht, wenn ihr Wochentag und ihre Uhrzeit gekommen sind ([benachrichtigungen.md](benachrichtigungen.md#wochenübersicht)). Wird wie alle `notify.*` nie zu `job.failed` |
| `problems.detect` | alle 5 Minuten und nach jedem Lauf des Abgleichs | Sucht Eingriffe in Filmarrs Abschrift der Dienste und schließt die, deren Ursache weg ist; ersetzt auf Wunsch hängende Downloads ([eingriffe.md](eingriffe.md)) |
| `problems.scan` | nach „Jellyfin scannen lassen“ | Sieht dem Scan zu (alle 10 Sekunden, höchstens einen Tag) und liest danach sofort Jellyfins Bibliothek ([eingriffe.md](eingriffe.md)) |
| `problems.services` | alle 10 Minuten | Fragt Radarr, Sonarr, Prowlarr und Bazarr nach Health-Meldungen, freiem Platz und gesperrten Indexern ([eingriffe.md](eingriffe.md)) |
| `playback.watch` | alle 30 Sekunden | Fragt Jellyfin nach laufenden Wiedergaben, dem Aktivitätsprotokoll und dem letzten Stand der Konten, je nachdem, was fällig ist ([wiedergaben.md](wiedergaben.md)). Eine Aufgabe, die mit `RetryLater` wiederkommt; der Zeitplan (alle 2 Minuten) holt sie nur zurück, wenn sie endet |
| `playback.purge` | täglich | Löscht Wiedergaben, die länger als eingestellt zurückliegen ([wiedergaben.md](wiedergaben.md#einstellungen)) |
| `quality.sync` | alle 6 Stunden und einmal beim Start | Schreibt die Qualitätsregeln als Profil „Filmarr“ in Radarr, Sonarr und Bazarr, aber nur bei eingeschalteten Regeln und nur, was dort anders ist; stellt keinen Titel um ([qualitaet.md](qualitaet.md#abgleich)). Läuft gerade ein Knopfdruck („Jetzt abgleichen“, „Auf Titel anwenden“), lässt er diese Runde aus (Ergebnis `skipped: busy`), denn der Knopfdruck schreibt die Regeln selbst. Ein fehlgeschlagener Lauf wird nicht wiederholt, der nächste kommt ohnehin |
| `transcoding.run` | alle 15 Sekunden, solange eine Datei läuft, sonst jede Minute | Verkleinert mit Tdarr die nächste Datei oder sieht der laufenden zu, nur bei eingeschaltetem Verkleinern ([verkleinern.md](verkleinern.md)). Eine Aufgabe, die mit `RetryLater` wiederkommt; der Zeitplan (alle 2 Minuten) holt sie nur zurück, wenn sie endet |
| `ai.advise` | nur auf Knopfdruck | Fragt das Modell, welche Möglichkeit eines Eingriffs es wählen würde ([ki.md](ki.md#rat-bei-eingriffen)). Führt nichts aus. Läuft einmal; eine Antwort, die das Modell nicht geben kann, ist `{"ok": false, "error": …}`, kein Fehler der Aufgabe |
| `ai.suggest` | nur auf Knopfdruck | Fragt das Modell nach Vorschlägen für eine Person oder alle, prüft die Antwort in Seerr oder in der Mediathek ([ki.md](ki.md#vorschläge-aus-dem-verlauf-und-aus-eigenen-worten)). Läuft einmal; eine Antwort, die das Modell nicht geben kann, ist `{"ok": false, "error": …}`, kein Fehler der Aufgabe |
| `ai.purge_calls` | täglich | Löscht Einträge im Protokoll der KI-Aufrufe, die älter als 90 Tage sind ([ki.md](ki.md#leitplanken)). Die übrigen `ai.*`-Aufgaben sind einzelne KI-Anfragen, die eine Person ausgelöst hat; sie laufen einmal, ohne Wiederholung |

## Verwalten

`JobQueue` bietet `get`, `list`, `cancel` (wartend oder laufend), `cancel_queued(dedupe_key)`
(nur den wartenden Job mit diesem Schlüssel, ein laufender läuft weiter; auch in der Transaktion
des Aufrufers), `retry` (fehlgeschlagene oder abgebrochene Jobs erneut einreihen) und `purge`.

Die Tabelle `job_schedules` hält pro wiederkehrender Aufgabe den nächsten Lauf. Dort lässt sich
eine Aufgabe abschalten (`enabled`) oder ihr Abstand ändern (`interval_override_seconds`).

Über die API, nur für Admins (die Systemseite der Oberfläche benutzt sie):

| Aufruf | Zweck |
| --- | --- |
| `GET /api/v1/system/jobs` | Aufgaben, neueste zuerst; Filter `status` (mehrfach), `kind`, `limit` (bis 200), `offset` |
| `POST /api/v1/system/jobs/{id}/retry` | Fehlgeschlagene oder abgebrochene Aufgabe neu einreihen; 409 bei anderen |
| `POST /api/v1/system/jobs/{id}/cancel` | Wartende oder laufende Aufgabe abbrechen (204); 409, wenn sie beendet ist |
| `GET /api/v1/system/schedules` | Wiederkehrende Aufgaben mit Abstand, letztem und nächstem Lauf, `active` |
| `PATCH /api/v1/system/schedules/{name}` | `{"enabled": false}` schaltet sie ab, `true` wieder an |
| `POST /api/v1/system/schedules/{name}/run` | Jetzt ausführen (202); läuft schon eine, kommt diese zurück |

## Tests

- Ein Test mit eigener Queue steuert die Zeit selbst: `JobQueue(..., clock=...)` nimmt eine
  eigene Uhr, und `await worker.run_until_idle()` führt alles aus, was gerade fällig ist.
  Beispiele stehen in `backend/tests/test_jobs.py`.
- Ein Test mit der ganzen Anwendung (Fixture `app`) hat schon einen laufenden Worker. Er reiht
  ein und wartet mit `await job_done(queue, job.id)` aus `backend/tests/support.py`.
  `run_until_idle()` ist nur für einen Worker, der nicht gestartet wurde: Auf dem laufenden
  kommt es dessen eigener Schleife in die Quere.

## Für den Probebetrieb offen

- Die tägliche Sicherung auf YAMS: Entsteht sie, gehören die Dateien `PUID:PGID`, und werden
  nach einer Woche die ältesten gelöscht?
- Verhalten bei `docker stop` mit laufenden Jobs (fünf Sekunden Frist, danach Abbruch und neuer
  Lauf nach dem Start), sobald es Jobs gibt, die länger laufen.
