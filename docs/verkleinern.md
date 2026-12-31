# Verkleinern: große Dateien mit Tdarr kleiner rechnen

Wer 4K nicht braucht, holt sich damit Platz zurück: Filmarr lässt
[Tdarr](https://tdarr.io) Filme und Folgen auf höchstens 1080p (oder 720p) umrechnen, prüft die
neue Datei und ersetzt erst dann das Original. Auf Wunsch geschieht das von selbst: neue Downloads
gleich nach dem Import, Torrents nach ihrer Seedzeit, der vorhandene Bestand nachts. Auf Wunsch
auch bei [großen Dateien](#große-dateien), die schon 1080p sind, etwa bei Remux-Dateien.

**Standardmäßig aus.** Eingeschaltet verkleinert Filmarr zunächst nur, was du selbst auswählst.
Von selbst erst, wenn du die Automatik dazuschaltest. So lässt sich alles an ein paar Filmen
ausprobieren. **Das Original ist danach weg**, rückgängig machen lässt sich das nicht.

Code: `backend/src/filmarr/core/transcoding/` (was passiert und wann), Adapter
`integrations/transcoder/` (Tdarr, mit Filmarrs eigenem Plugin `tdarr_plugin.js`), Einstellungen
`transcoding` (`core/settings/sections/transcoding.py`), Job `transcoding.run`
(`jobs/handlers/transcoding.py`), API `api/v1/transcoding.py`, Statistik
`core/stats/savings.py`, Migrationen `0016` und `0017`, Seiten
`frontend/src/routes/transcoding/` und `routes/settings/transcoding/`, Bausteine unter
`frontend/src/lib/transcoding/`.

## Einrichten

### 1. Tdarr

Mit [arr](https://github.com/Opa3/arr) ist das ein Befehl: `sudo arr add tdarr`, für die
Grafikkarte `sudo arr gpu on`, dann `sudo arr connect filmarr` (trägt Tdarr in Filmarr ein).
Weiter bei Schritt 3.

In einer eigenen Compose-Datei (bei YAMS `docker-compose.custom.yaml`, die Variablen sind die aus
dessen `.env`; ohne YAMS eigene Werte einsetzen):

```yaml
services:
  tdarr:
    image: ghcr.io/haveagitgat/tdarr:latest
    container_name: tdarr
    restart: unless-stopped
    environment:
      - TZ=Europe/Berlin
      - PUID=${PUID}
      - PGID=${PGID}
      - serverIP=0.0.0.0
      - serverPort=8266
      - webUIPort=8265
      - internalNode=true
      - inContainer=true
      - nodeName=tdarr
      - auth=true
      - seededApiKey=${TDARR_API_KEY}
      - apiKey=${TDARR_API_KEY}
    volumes:
      - ./tdarr/server:/app/server
      - ./tdarr/configs:/app/configs
      - ./tdarr/logs:/app/logs
      - ${MEDIA_DIRECTORY}:/data               # derselbe Pfad wie bei Radarr und Sonarr
      - ${MEDIA_DIRECTORY}/transcode:/temp     # hier entsteht die neue Datei
    devices:
      - /dev/dri:/dev/dri                      # Grafik im Prozessor (Intel, AMD)
    ports:
      - 8265:8265                              # Weboberfläche von Tdarr
```

Vorher einmal einen eigenen Schlüssel in die `.env` schreiben, dann `docker compose up -d` (bei
YAMS `yams restart`):

```sh
echo "TDARR_API_KEY=tapi_$(openssl rand -hex 16)" >> .env
```

Tdarr legt beim ersten Start damit den Benutzer `admin` an; sein Passwort ist der Schlüssel.
Wer Tdarr schon laufen hat, erzeugt den Schlüssel dort unter **Tools → API Keys**.

Zwei Dinge in Tdarr:

- Auf dem Tab „Tdarr“ im Abschnitt **Staging** muss **„Auto accept successful transcodes“ aus**
  sein (Vorgabe). Sonst ersetzt Tdarr das Original, bevor Filmarr die neue Datei geprüft hat;
  Filmarr verkleinert dann nichts und sagt es.
- Keine eigenen Bibliotheken auf dieselben Medienordner richten, sonst kommen sich beide in die
  Quere. Filmarr legt sich seine selbst an („Filmarr: /data/movies“), ohne dass Tdarr sie von
  sich aus durchsucht.

### 2. Verbindung in Filmarr

**Einstellungen → Verbindungen → Tdarr:** Adresse `http://tdarr:8266` und der Schlüssel von oben
(ohne Anmeldung in Tdarr leer lassen), „Verbindung testen“, speichern.

Damit nur umgerechnet wird, wenn niemand schaut, muss auch **Jellyfin** verbunden sein; ohne
Jellyfin verkleinert Filmarr mit dieser Einstellung nichts.

### 3. Einschalten und ausprobieren

1. **Einstellungen → Verkleinern:** Zielformat wählen, „Verkleinern einschalten“, speichern.
2. Auf der Seite eines Films steht jetzt die Karte „Verkleinern“: „Jetzt verkleinern“. Alle
   Dateien über der Zielauflösung zeigt auch die Seite **Verkleinern** in der Seitenleiste.
3. Die fertige Datei in Jellyfin ansehen: Bild, Ton, Untertitel.
4. Passt alles, „Neue Downloads von selbst verkleinern“ und dann „Vorhandene Dateien von selbst
   verkleinern“ einschalten.

## Was mit einer Datei passiert

1. **Finden.** Filmarr liest in Radarr und Sonarr, welche Dateien breiter oder höher als das
   Ziel sind (erst ab 10 % darüber, 1088 Zeilen bleiben also), und, wenn eingeschaltet, welche
   [viel Platz pro Stunde brauchen](#große-dateien).
2. **Warten**, bis sie dran ist (unten: wann).
3. **Umrechnen.** Filmarr reiht sie in Tdarr ein, immer nur eine. Die neue Datei entsteht im
   Arbeitsordner, das Original bleibt unberührt.
4. **Prüfen.** Die neue Datei muss so lang sein wie das Original (auf 3 Sekunden oder 1 %), die
   Zielauflösung einhalten, das gewählte Videoformat haben, alle Tonspuren enthalten, ohne HDR
   sein (außer du behältst es) und kleiner sein. Sonst wird sie verworfen und das Original bleibt.
5. **4K-Schutz** in Radarr oder Sonarr (unten).
6. **Ersetzen.** Tdarr setzt die neue Datei an die Stelle des Originals. Haben Radarr oder
   Sonarr die Datei inzwischen ersetzt oder umbenannt (Upgrade), bleibt ihre, und die
   umgerechnete wird verworfen.
7. **Nachziehen.** Radarr oder Sonarr lesen den Titel neu ein, Jellyfin erfährt es.
8. **Torrent** löschen, wenn alles stimmt (unten).

Die Seite **Verkleinern** zeigt den Fortschritt mit Restzeit und Encoder, wie viel Platz schon
gewonnen ist, was noch offen ist und was ausgelassen wurde oder fehlschlug, mit Grund. Was
verkleinert wurde oder fehlschlug, steht auch im Verlauf des Titels.

## Wann verkleinert wird

| | wartet auf das Zeitfenster | wartet auf die Seedzeit | wartet, solange jemand schaut |
| --- | --- | --- | --- |
| Von Hand („Jetzt verkleinern“) | nein | nein | ja |
| Neue Downloads (Automatik) | nein | ja | ja |
| Vorhandene Dateien (Automatik) | ja | ja | ja |

- Zuerst kommt, was du ausgewählt hast, dann neue Downloads, dann der Bestand, die größte Datei
  zuerst.
- **Neu** ist, was nach dem Einschalten der Automatik dazugekommen ist, auch ein Upgrade.
- **Zeitfenster:** Vorgabe 02:00 bis 06:00, auch über Mitternacht möglich. Eine Datei, die im
  Fenster begonnen hat, wird zu Ende gerechnet.
- **Jemand schaut:** Filmarr fragt Jellyfin. Mit „Laufende Umwandlung abbrechen“ (Vorgabe) hört
  Tdarr auf und fängt später von vorn an, sonst läuft die Datei zu Ende und nur keine neue beginnt.
  Eine fertig umgerechnete Datei wird nicht weggeworfen, sie ersetzt das Original, sobald niemand
  mehr schaut.
- **Nie verkleinern:** Knopf auf der Titelseite. Bricht auch eine laufende Umwandlung ab.

## Torrents

Eine Datei aus einem Torrent wartet, bis er so lange geseedet hat wie eingestellt (Vorgabe 72
Stunden, 0 heißt sofort) oder qBittorrent ihn nicht mehr seedet. Bei privaten Trackern die
Seedzeit mindestens so hoch wie deren Regel setzen. Usenet-Downloads werden sofort verkleinert.

Nach dem Verkleinern hält der Torrent noch das große Original fest; der Platz ist erst frei, wenn
er weg ist. Mit „Torrent danach löschen“ (Vorgabe an) nimmt Filmarr ihn samt seinen Dateien aus
qBittorrent, aber nur, wenn

- alle seine Dateien, die zu verkleinern sind, verkleinert sind,
- die Seedzeit erreicht ist,
- er in der Kategorie von Radarr oder Sonarr liegt (oder in einer, die bei der Verbindung zu
  qBittorrent eingetragen ist),
- Radarr oder Sonarr ihn nicht mehr in ihrer Warteschlange haben,
- kein anderer Torrent dieselben Dateien nutzt (Cross-Seed) und
- seine Dateien nicht die der Bibliothek sind.

Sonst bleibt er; der Verlauf sagt, warum.

## Zielformat

| Einstellung | Vorgabe | |
| --- | --- | --- |
| Höchste Auflösung | 1080p | oder 720p |
| Video | H.264 | spielt jeder Browser ohne Umrechnen; H.265 ist kleiner, muss aber auf manchen Geräten beim Abspielen umgewandelt werden |
| Ton | AAC | spielt jeder Browser; 5.1 bleibt 5.1, mehr Kanäle werden 5.1. **Atmos und DTS-HD gehen dabei verloren**: Wer eine Anlage dafür hat, wählt „Unverändert lassen“ |
| Dateiformat | behalten | MP4 bleibt MP4, sonst MKV. „MP4“ spielt ohne Umpacken im Browser |
| Qualität | mittel | hoch, mittel, klein: wie groß die Datei wird, siehe unten |
| HDR behalten | aus | nur bei H.265; aus wird HDR zu SDR, das sieht auf jedem Bildschirm richtig aus |

Alle Ton- und Untertitelspuren bleiben (nur Teletext und Closed Captions fallen weg, die passen in
kein Zielformat). Eine Datei mit Bild-Untertiteln (PGS) oder gestalteten Untertiteln (ASS) bleibt
auch bei „MP4“ eine MKV. Dolby Vision geht beim Umrechnen verloren; Dateien ohne HDR10-Grundlage
(Profil 5) bleiben, wie sie sind.

### Qualität und Größe

Die Qualität legt fest, wie viel Datenrate das Bild bekommt, und damit die Größe. Die Werte gelten
für jeden Encoder, ob Grafikkarte oder Prozessor:

| Film von zwei Stunden | Hoch | Mittel | Klein |
| --- | --- | --- | --- |
| 1080p, H.264 | etwa 8 GB | etwa 5 GB | etwa 3 GB |
| 1080p, H.265 | etwa 5,5 GB | etwa 3,5 GB | etwa 2 GB |

Dazu kommt jede weitere Tonspur (5.1 etwa 0,4 GB). 720p braucht gut die Hälfte. Hat die Quelle
selbst wenig Datenrate, nimmt Filmarr höchstens 70 % davon, damit die Datei kleiner wird. Eine
andere Qualität gilt für alles, was danach verkleinert wird; fertige Dateien bleiben, ihr Original
ist gelöscht.

### Große Dateien

Auch eine Datei in 1080p kann sehr groß sein, ein Remux braucht oft über 10 GB pro Stunde. Mit
**„Auch große Dateien verkleinern“** (Vorgabe aus) nimmt Filmarr auch Dateien, die nicht über der
Zielauflösung liegen, sobald sie mindestens so viele GB pro Stunde brauchen wie eingestellt
(Vorgabe 5, erlaubt 2 bis 50). Die übliche Größe eines 1080p-Downloads, 2 bis 5 GB pro Stunde,
bleibt damit meist unberührt.

- Die Auflösung bleibt, nichts wird hochgerechnet. Die Datei bekommt die Datenrate der gewählten
  Qualität wie oben, Ton, HDR und Dateiformat richten sich nach den Einstellungen.
- Die Spieldauer kommt aus der Datei selbst, wie Radarr und Sonarr sie lesen. Fehlt sie, zählt
  die Datei nicht.
- **Nichts wird zweimal verkleinert**, auch wenn eine verkleinerte Datei noch über der Grenze
  liegt (etwa bei „Hoch“ mit unverändertem Ton): Filmarr merkt sich, was es geschrieben hat, und
  markiert die neue Videospur mit „Filmarr“. Eine niedrigere Zielauflösung gilt für solche
  Dateien trotzdem.
- Einzelne Titel nimmst du wie sonst mit „Nie verkleinern“ aus.

## Radarr und Sonarr: kein neuer 4K-Download

Ohne Vorkehrung fänden Radarr und Sonarr die kleinere Datei schlechter und lüden wieder 4K. Vor
dem Ersetzen stellt Filmarr den Titel deshalb auf eine Kopie seines Profils, „… (max 1080p)“, die
nichts darüber erlaubt. Nach dem neuen Einlesen trägt Filmarr bei der Datei wieder die alte
Qualität und die Überwachung ein. Radarr und Sonarr halten den Titel damit für gut genug und
suchen nichts Neues. Bei Serien gilt die Kopie für die ganze Serie, neue Folgen kommen höchstens
in 1080p. Ändert sich das ursprüngliche Profil, übernimmt die Kopie das beim nächsten
Verkleinern eines Titels damit.

Damit gar nicht erst 4K geladen wird, die [Qualitätsregeln](qualitaet.md) auf höchstens 1080p
stellen.

## Grafikkarte

Ohne Grafikkarte rechnet der Prozessor, das kann je Film viele Stunden dauern. Eine
Grafikkarte, auch die im Prozessor eingebaute (Intel Quick Sync, AMD), ist viel schneller.
Tdarr muss sie sehen (`/dev/dri`, siehe oben); läuft Docker selbst in einem Container oder einer
virtuellen Maschine, muss sie zuerst dorthin durchgereicht werden
([arr: Grafikkarte und Tdarr](https://github.com/Opa3/arr/blob/main/docs/grafikkarte.md)).

Filmarrs Plugin probiert an den ersten Bildern jeder Datei, was wirklich geht (Quick Sync,
VA-API, NVENC, zuletzt der Prozessor), und nimmt das Erste. Welchen Encoder es nimmt, steht bei
der laufenden Datei: `…_qsv`, `…_vaapi` oder `…_nvenc` ist die Grafikkarte, `libx264` und
`libx265` sind der Prozessor. Sind in Tdarr keine Worker eingestellt, stellt Filmarr je einen für
Prozessor und Grafikkarte ein.

Bei HDR-Filmen, die zu SDR werden, rechnet der Prozessor die Farben um, weil die Umrechnung der
Intel-Grafik zu dunkel werden kann. Dekodieren und Kodieren macht weiter die Grafikkarte (bei
NVIDIA und HDR10 auch die Farben). Das dauert etwas länger als bei Filmen ohne HDR.

## Wenn nichts passiert

| Meldung | Was tun |
| --- | --- |
| Die Automatik ist aus | Von Hand auswählen oder die Automatik einschalten |
| Die vorhandenen Dateien warten auf das Zeitfenster | Bis zum Fenster warten oder „Jetzt verkleinern“ |
| Jemand schaut gerade | Geht von selbst weiter |
| Filmarr kann nicht sehen, ob jemand schaut | Jellyfin verbinden, oder „Nur wenn niemand schaut“ ausschalten |
| In Tdarr ist „Auto accept successful transcodes“ an | In Tdarr ausschalten |
| Tdarr ist pausiert | In Tdarr fortsetzen |
| Tdarr findet die Datei nicht | Tdarr muss die Medien unter denselben Pfaden sehen wie Radarr und Sonarr, sonst unter „Pfade“ übersetzen (`/data/media=/media`, mehrere mit `;`) |
| Kein Encoder hat funktioniert | Der Bericht des Jobs in Tdarr sagt, warum |

## Statistik

Oben auf der Seite **Verkleinern** lässt sich von **Übersicht** auf **Statistik** umschalten (auch
direkt unter `/transcoding?view=stats`):

- **Zahlen:** wie viel insgesamt gespart ist und für etwa wie viele weitere Filme das Platz ist,
  um wie viel die Dateien im Schnitt kleiner wurden, gespart pro Film und pro Folge, was bei den
  offenen Dateien noch möglich ist, wie lange ein Film dauert und wie viele mit der Grafikkarte
  gerechnet wurden.
- **Verlauf:** gespart je Tag (30 Tage), Woche (12 Wochen) oder Monat (12 Monate), Filme und
  Serien getrennt, wahlweise zusammengezählt. Die Werte stehen darunter auch als Tabelle.
- **Größte Ersparnis:** die fünf Dateien, bei denen am meisten frei wurde.

So wird gerechnet:

- Jede fertig verkleinerte Datei zählt, auch wenn sie später gelöscht oder durch ein Upgrade
  ersetzt wurde. Erst wenn die Verbindung zu Radarr oder Sonarr entfernt wird, fallen ihre
  Zahlen weg.
- **Noch möglich** ist eine Schätzung: Die offenen Dateien schrumpfen so wie die fertigen im
  Schnitt. Sie steht erst ab drei fertigen Dateien da.
- **Platz für weitere Filme** teilt das Gesparte durch die Größe eines verkleinerten Films im
  Schnitt.
- **Dauer** zählt vom Einreihen in Tdarr, bis die neue Datei fertig ist; das Warten, bis niemand
  mehr schaut, gehört nicht dazu. „So schnell wie Abspielen“ teilt die Spieldauer durch diese
  Zeit. Für Dateien, die mit 0.9.0 verkleinert wurden, ist die Spieldauer nicht bekannt, und die
  Dauer reicht bis zur Übernahme der neuen Datei.

## Was gespeichert wird

`transcode_items` hält jede Film- und Folgendatei, die zu verkleinern ist, mit Stand, Grund und
Größe vorher und nachher, dazu für die Statistik, wann die neue Datei fertig war und wie lange
die Datei spielt; `transcode_exclusions` die Titel, die nie verkleinert werden;
`transcode_status` in einer Zeile, warum gerade nichts läuft. Im Verlauf (`events`):
`transcoding.requested` (wer „Jetzt verkleinern“ gedrückt hat), `transcoding.done`,
`transcoding.failed`, `transcoding.torrent_removed`, `transcoding.torrent_kept`.
Benachrichtigungen dazu gibt es noch nicht.

## API

Alle Aufrufe unter `/api/v1/transcoding`, nur für Admins; `…/convert` und `…/scan` antworten 409,
wenn das Verkleinern aus ist, und 502, wenn ein Dienst nicht antwortet:

| Aufruf | Zweck |
| --- | --- |
| `GET /transcoding` | Stand: warum nichts läuft (`waiting`), die laufende Datei, Zahlen und gewonnener Platz |
| `GET /transcoding/items` | Dateien seitenweise, `group` = `open`, `done` oder `left` |
| `GET /transcoding/stats` | Die Statistik: Summen, Verlauf (`period` = `days`, `weeks` oder `months`, `tz`), größte Ersparnis |
| `POST /transcoding/scan` | Dateien in Radarr und Sonarr neu einlesen |
| `POST /transcoding/items/{id}/convert` | Eine Datei jetzt verkleinern (ohne Zeitfenster und Seedzeit) |
| `GET /transcoding/titles/{id}` | Die Dateien eines Films oder einer Serie |
| `POST /transcoding/titles/{id}/convert` | Alle jetzt verkleinern |
| `PUT` / `DELETE /transcoding/titles/{id}/exclusion` | Nie verkleinern / wieder verkleinern lassen |

## Von Claude gewählt

Nicht abgestimmt, im Probebetrieb prüfen:

- Vorgaben: H.264 mit AAC, Dateiformat behalten, Qualität mittel, Seedzeit 72 Stunden, Fenster
  02:00 bis 06:00, Automatik aus, „Torrent danach löschen“ an.
- Immer nur eine Datei gleichzeitig.
- Nur was mindestens 10 % über dem Ziel liegt, oder, wenn eingeschaltet, was mindestens so viel
  pro Stunde braucht wie die Grenze (Vorgabe aus, 5 GB).
- Wer „Jetzt verkleinern“ drückt, will nicht auf Zeitfenster oder Seedzeit warten, aber nie
  gegen eine laufende Wiedergabe rechnen.
- Ist das Ergebnis größer als das Original, bleibt das Original („Bleibt so“, kein Fehler).

## Für den Probebetrieb offen

Der Ablauf lief mit einem echten Tdarr 3.14, aber ohne Grafikkarte; Radarr, Sonarr, Jellyfin und
qBittorrent waren nachgebaut.

- Quick Sync, VA-API und NVENC auf echter Hardware, samt HDR zu SDR.
- Ob Radarr und Sonarr die Profilkopie, das neue Einlesen und die zurückgesetzte Qualität wie
  erwartet annehmen.
- Wie lange eine Umwandlung auf der Grafik im Prozessor dauert und ob „mittel“ gut genug
  aussieht.
