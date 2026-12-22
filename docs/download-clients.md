# Download-Clients: SABnzbd und qBittorrent

Die Adapter für SABnzbd (Usenet) und qBittorrent (Torrents) lesen, was in den Clients liegt,
und greifen bei einzelnen Downloads ein: pausieren, fortsetzen, entfernen, bei SABnzbd auch
einen fehlgeschlagenen Download wiederholen. Downloads hinzufügen können sie nicht, das machen
Radarr und Sonarr. Sie speichern nichts und haben keine eigene Oberfläche. Was mit den Daten
geschieht (Spur eines Titels, Diagnose, Eingriffe über Hermes), entscheidet der Kern.

Code: `backend/src/filmarr/integrations/download_clients/`

| Datei            | Inhalt                                                                  |
| ---------------- | ----------------------------------------------------------------------- |
| `base.py`        | Die Schnittstellen `DownloadClient` und `UsenetClient`, alle Datentypen und die Helfer für Kategorien und Kennungen. Nur diese Datei darf der Rest von Filmarr importieren. |
| `sabnzbd.py`     | SABnzbd, gebaut gegen die API von SABnzbd 4.5 und 5.1.                  |
| `qbittorrent.py` | qBittorrent, gebaut gegen die WebAPI von qBittorrent 5.0 bis 5.2, mit den alten Namen von 4.x als Rückfall. |

## Benutzen

```python
from filmarr.integrations.download_clients.base import DownloadClient, UsenetClient
from filmarr.integrations.registry import build_adapter

async with build_adapter(config) as adapter:       # config: Verbindung der Art sabnzbd oder qbittorrent
    client: DownloadClient = adapter
    ours = await client.downloads(categories=["radarr", "sonarr"])
    await client.pause(ours[0].download_id, categories=["radarr", "sonarr"])
    if isinstance(client, UsenetClient):            # nur SABnzbd
        await client.retry(download_id, categories=["radarr", "sonarr"])
```

`status()` wirft nie, auch nicht bei falschen Zugangsdaten oder einer Adresse, unter der etwas
anderes antwortet. Alle anderen Methoden werfen die Fehler aus `integrations/base.py`.

## Was die Adapter können

| Methode                          | SABnzbd | qBittorrent | Was sie tut                                   |
| -------------------------------- | :-----: | :---------: | --------------------------------------------- |
| `downloads(categories=…)`        | ✓       | ✓           | Alle Downloads oder die der Kategorien        |
| `get(download_id, categories=…)` | ✓       | ✓           | Ein Download oder `None`                      |
| `overview()`                     | ✓       | ✓           | Geschwindigkeit, Pause, freier Platz, Verbindung |
| `pause` / `resume`               | ✓       | ✓           | Einen Download anhalten oder fortsetzen       |
| `remove(…, delete_files=False)`  | ✓       | ✓           | Einen Download entfernen, Dateien nur auf Wunsch |
| `pause_all` / `resume_all`       | ✓       | ✓           | Alles in den Kategorien anhalten oder fortsetzen |
| `retry`                          | ✓       |             | Einen fehlgeschlagenen Download wiederholen   |
| `pause_queue` / `resume_queue`   | ✓       |             | Den ganzen Client anhalten oder fortsetzen    |

## Die gemeinsame Sicht

Beide Clients liefern `Download`. Der Zustand ist für Usenet und Torrents derselbe, das Wort
des Clients steht daneben in `client_state`:

| `state`       | Bedeutung                                     | SABnzbd                              | qBittorrent |
| ------------- | --------------------------------------------- | ------------------------------------ | ----------- |
| `queued`      | wartet                                        | Queued, Grabbing, Propagating        | queuedDL    |
| `downloading` | lädt                                          | Downloading, Fetching                | downloading, forcedDL, metaDL, forcedMetaDL, allocating |
| `stalled`     | steht: will laden, bekommt aber nichts        |                                      | stalledDL   |
| `paused`      | angehalten, bevor er fertig war               | Paused                               | stoppedDL (pausedDL) |
| `processing`  | prüft, repariert, entpackt oder verschiebt (`stage`) | Checking, im Verlauf alles zwischen Download und Ende | checkingDL, checkingUP, checkingResumeData, moving |
| `seeding`     | fertig und wird weiter geteilt                |                                      | uploading, stalledUP, queuedUP, forcedUP |
| `completed`   | fertig und in Ruhe                            | Completed                            | stoppedUP (pausedUP) |
| `error`       | fehlgeschlagen oder kaputt, Grund in `error`  | Failed                               | error, missingFiles, unknown |

`stage` sagt bei `processing`, was der Client tut: `verifying`, `repairing`, `unpacking`,
`moving` oder `script`. Ein Wort, das der Adapter nicht kennt, bricht nichts ab: Bei SABnzbd
gilt es in der Queue als wartend und im Verlauf als Nachbearbeitung, bei qBittorrent zählt die
Endung (`…DL` lädt, `…UP` ist fertig).

Weitere Regeln:

- `download_id` ist genau die `downloadId` von Radarr und Sonarr: bei qBittorrent der Info-Hash
  in Großbuchstaben, bei SABnzbd die `nzo_id`. Verglichen wird mit `download_key()`, ohne
  Rücksicht auf Groß- und Kleinschreibung.
- Zeiten sind UTC, Größen Bytes, Geschwindigkeiten Bytes je Sekunde, Dauern `timedelta`,
  `progress` ein Anteil von 0.0 bis 1.0. Was ein Client nicht weiß, ist `None`.
- SABnzbd nennt keine Geschwindigkeit je Download, nur für den ganzen Client
  (`overview().download_speed`). `download_speed` ist dort immer `None`.
- Nur Torrents haben `torrent` (Quellen verbunden und im Schwarm, Verfügbarkeit, Verhältnis,
  Upload, Seed-Zeit), nur Usenet-Downloads haben `usenet` (Hinweise von SABnzbd wie
  `DUPLICATE` oder `PROPAGATING 12 min`, die aktuelle Aktion, ob ein Wiederholen geht).
- Ein einzelner Eintrag, den der Adapter nicht lesen kann, fehlt in der Liste, statt die ganze
  Abfrage scheitern zu lassen. Nur wenn kein Eintrag lesbar ist, ist die Antwort ein Fehler.

## Kategorien: Filmarr greift nur bei Radarr und Sonarr ein

Beide Clients laden auch für andere Programme und für Downloads, die jemand von Hand anlegt.
Deshalb gilt:

- **Lesen** darf alles: `downloads()` ohne Kategorien zeigt den ganzen Client. Mit
  `categories` nur diese Kategorien; eine leere Liste heißt „nichts“ und fragt den Client gar
  nicht erst.
- **Jeder ändernde Aufruf** braucht die Kategorien von Radarr und Sonarr. Der Kern gibt sie mit,
  der Adapter liest sie nicht selbst. Ohne Kategorie gibt es `ValueError`. Liegt der Download
  nicht in diesen Kategorien, ändert der Adapter nichts und antwortet `False` (bei `retry`
  `None`).
- Eine Kennung, die der Client als „alle“ oder als Liste lesen würde (`all`, `failed`,
  `completed`, Kommas, `|`), lehnt der Adapter mit `InvalidDownloadIdError` ab, bevor er
  etwas schickt. `pause_all` und `resume_all` nennen jeden Download einzeln, nie mit dem Wort
  `all`.
- `pause_all` hält an, was noch lädt oder wartet. Fertige Torrents teilen weiter. `resume_all`
  setzt nur fort, was mitten im Laden angehalten wurde; ein fertiger, angehaltener Torrent
  bleibt angehalten.
- `pause_queue` und `resume_queue` (nur SABnzbd) sind die einzigen Aufrufe, die über die
  Kategorien hinaus wirken: SABnzbd hält dann alles an, auch fremde Downloads. Verloren geht
  dabei nichts.
- Dateien löscht `remove` nur mit `delete_files=True`. qBittorrent löscht dann alles, was der
  Torrent geladen hat, auch einen fertigen Download. SABnzbd löscht nur, was es von einem
  unfertigen oder fehlgeschlagenen Download hat, nie den Ordner eines fertigen. Ein Eintrag aus
  dem Verlauf von SABnzbd wandert in dessen Archiv, so wie SABnzbd es von sich aus macht.

SABnzbd schreibt Kategorien klein, der Adapter vergleicht sie deshalb klein. Die Kategorie `*`
von SABnzbd heißt bei Filmarr „keine Kategorie“ (`category == ""`); man kann sie lesen, aber
nichts darin ändern. qBittorrent vergleicht genau, eine Unterkategorie (`radarr/4k`) ist eine
eigene Kategorie.

## SABnzbd

- Der API-Key steht in der Adresse (`apikey=…`), SABnzbd liest keinen Header. Diese Adresse
  steht in keiner Fehlermeldung: Fehler nennen den Namen der Verbindung und den Status. httpx
  schreibt Adressen nur auf der Stufe INFO ins Log, die Filmarr abschaltet, und der Key ist als
  Geheimnis angemeldet.
- Falscher Key: Neuere Versionen antworten mit HTTP 403, ältere mit HTTP 200 und Text. Beides
  wird zu „access denied“. `status()` rät dann zum API-Key aus Config → General, nicht zum
  NZB-Key. Lehnt SABnzbd schon den Aufruf ohne Key ab, liegt es an der Adresse, und `status()`
  verweist auf `host_whitelist`.
- Kennungen: Bis 4.x vergibt SABnzbd `SABnzbd_nzo_…`, neuere Versionen eine UUID. Der Adapter
  nimmt jede Kennung, die SABnzbd ausgibt, und prüft nur, dass sie ein einzelnes Wort ist. Eine
  Liste bekannter Formate wäre die Falle, in die AudioARR mit den UUIDs gelaufen ist.
- Ein Download steht in der Queue, solange er lädt, und ab der Nachbearbeitung im Verlauf.
  `downloads()` liest erst die Queue, dann den Verlauf; steht ein Download kurz in beiden, gilt
  der Eintrag im Verlauf. Vom Verlauf liest der Adapter je Kategorie die neuesten 100 Einträge
  (Radarr und Sonarr schauen auf 60).
- `retry` gibt die Kennung zurück, unter der SABnzbd den Download neu einreiht. Sie kann sich
  ändern. Geht das Wiederholen nicht (SABnzbd hat die NZB nicht mehr), gibt es einen Fehler.
- `overview()`: freier Platz ist der kleinere Wert von Download- und Zielordner. Die Verbindung
  ist `disconnected`, wenn jeder aktive News-Server einen Fehler meldet.

## qBittorrent

- **Anmeldung** nach dem, was die Verbindung enthält: ein API-Key (ab qBittorrent 5.2.0) geht
  als `Authorization: Bearer` mit jeder Anfrage und gewinnt gegen Benutzername und Passwort.
  Sonst meldet sich der Adapter mit Benutzername und Passwort an und erneuert die Sitzung von
  selbst, wenn qBittorrent sie vergessen hat. Ohne beides gehen Anfragen ohne Anmeldung raus;
  das klappt, wenn qBittorrent Filmarrs Adresse ohne Anmeldung zulässt.
- **Schutz vor der Sperre:** qBittorrent sperrt eine Adresse nach einigen fehlgeschlagenen
  Anmeldungen. Hat qBittorrent Zugangsdaten abgelehnt, versucht kein Adapter im selben Prozess
  sie in den nächsten 5 Minuten noch einmal. Die Meldung sagt, wann es weitergeht.
- Das Sitzungs-Cookie wird als Geheimnis angemeldet. Tracker-Adresse und Magnet-Link enthalten
  den Passkey und werden nie gelesen; ein Name, der ein Link ist, wird auf den Host gekürzt.
- `overview()` liest `sync/maindata`, weil nur dort der freie Platz steht. Die Antwort enthält
  alle Torrents und kann bei sehr vielen groß werden. qBittorrent hat keinen Schalter, der
  alles anhält: `paused` ist immer `False`.
- Vor qBittorrent 5.0 hießen `torrents/stop` und `torrents/start` noch `pause` und `resume`.
  Antwortet qBittorrent mit 404, nimmt der Adapter die alten Namen.

## Eigene Entscheidungen

Vorgegeben war dazu nichts. Diese Punkte lassen sich ändern:

- Ein gemeinsamer Zustand mit acht Werten, dazu das Wort des Clients und die Stufe der
  Nachbearbeitung.
- Lesen sieht alles, Ändern nur die mitgegebenen Kategorien. „Alles pausieren“ heißt „alles in
  den Kategorien“; den ganzen Client hält nur `pause_queue` an.
- Fertige Torrents teilen bei `pause_all` weiter, `resume_all` startet keine fertigen Torrents.
- Ein Eintrag aus dem Verlauf von SABnzbd geht ins Archiv statt endgültig weg.
- 100 Einträge Verlauf je Kategorie, 5 Minuten Pause nach abgelehnten qBittorrent-Zugangsdaten.

## Tests

`backend/tests/integrations/download_clients/`: `FakeSabnzbd` und `FakeQBittorrent` spielen die
Clients hinter `httpx.MockTransport`, die Antworten liegen unter `fixtures/sabnzbd/` und
`fixtures/qbittorrent/`. Namen, Adressen und Schlüssel darin sind erfunden. Die Tests decken
alte und neue Kennungen, alte und neue Anmeldungen, fremde Kategorien und alle Fehlerfälle ab.

## Für den Probebetrieb offen

Die Adapter sind gegen die API-Beschreibungen gebaut, aber noch nie gegen einen echten Client
gelaufen. Beim Probebetrieb zu prüfen:

- Stimmen die Antworten der eingesetzten Versionen mit den Testdaten überein, vor allem Queue
  und Verlauf von SABnzbd und `torrents/info` von qBittorrent?
- Wie heißen die Kategorien von Radarr und Sonarr in beiden Clients? Der Kern muss genau diese
  mitgeben.
- SABnzbd: Filtert der Verlauf nach `nzo_ids`? Wo steht die neue Kennung in der Antwort von
  `retry`? Welches Format hat `pause_int` bei einer zeitlich begrenzten Pause?
- qBittorrent: Steht `free_space_on_disk` in `sync/maindata` (die Doku nennt es nicht)? Läuft
  ein API-Key, und wie viele Fehlversuche bis zur Sperre?
- Reichen 100 Einträge Verlauf je Kategorie bei SABnzbd?
- Ist `stoppedUP` als „fertig“ richtig, oder hält Radarr fertige Torrents auf andere Weise an?
