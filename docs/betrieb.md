# Betrieb

Wie Filmarr läuft: Image und Versionen, Zugang zum Image, Compose-Eintrag, erste
Inbetriebnahme, Sicherung und Wiederherstellung, Neustart, Überwachung und der Weg zurück auf
eine ältere Version. Code: `Dockerfile`, `docker/entrypoint.sh`, `backend/src/filmarr/backup.py`,
`db/migrate.py`, Job in `jobs/handlers/backup.py`, API in `api/v1/system.py`, Befehle in
`__main__.py`, Neustart in `restart.py`, Metriken in `api/metrics.py` und
`core/system/metrics.py`.

Filmarr rollt sich nie selbst aus: Eine neue Version kommt nur, wenn jemand sie im
Compose-Eintrag einträgt.

## Image und Versionen

Die CI lädt jedes Image von `main` und jedes Versions-Tag nach `ghcr.io/opa3/filmarr`
([ci.md](ci.md#image-tags)): `main` und `sha-<commit>` für den Stand von `main`, `1.2.3` und
`1.2` für ein Release, `latest` für das höchste veröffentlichte Release. Im Betrieb steht eine
feste Version oder [`latest`](#latest-statt-fester-version), nie `main`.

So entsteht ein Release:

1. In einem Pull Request `version` in `backend/pyproject.toml` und `frontend/package.json`
   erhöhen (SemVer) und in `backend/` `uv lock` laufen lassen (die Lockdatei enthält die
   Version). Die Version in [`docker/compose.example.yaml`](../docker/compose.example.yaml)
   (`FILMARR_VERSION:-…`) und im Compose-Eintrag unten mit erhöhen.
2. Im selben Pull Request das Änderungsprotokoll zusammenfügen:
   `python scripts/changelog.py release 1.2.3`. Das schreibt den Abschnitt in
   [CHANGELOG.md](../CHANGELOG.md) und löscht die Schnipsel aus `changelog.d/`.
3. Nach dem Merge auf `main` das Release auf GitHub mit dem Tag `v1.2.3` veröffentlichen.
   Ein vorbereiteter Link füllt Tag, Ziel, Titel und Text schon aus:
   `https://github.com/Opa3/Filmarr/releases/new?tag=v1.2.3&target=main&title=…&body=…`
   (der Text ist der neue Abschnitt aus `CHANGELOG.md`, URL-kodiert). `target=main` gehört
   immer dazu, sonst kann das Tag auf einem anderen Stand landen. Das Tag entsteht erst beim
   Veröffentlichen auf GitHub.
4. Die CI prüft, dass Tag und Version zusammenpassen, lädt `1.2.3` und `1.2` hoch und setzt
   `latest` auf das höchste Release. Danach prüfen: Der Lauf des Tags ist grün, und das Release
   zeigt den Text vollständig.

### `latest` statt fester Version

Statt der Nummer lässt sich `ghcr.io/opa3/filmarr:latest` eintragen. `latest` ist immer das
höchste veröffentlichte Release, nie der Stand von `main` und nie eine Vorabversion. Docker holt
dafür aber nicht von selbst etwas Neues: Ein Update ist dann
`docker compose pull filmarr && docker compose up -d filmarr`. Soll jedes `up` das neueste
Release holen, kommt `pull_policy: always` in den Eintrag.

- Ein Update ändert keine Nummer mehr: vorher [CHANGELOG.md](../CHANGELOG.md) lesen.
- Zurück geht es nur, wenn statt `latest` wieder die vorige Nummer im Eintrag steht
  ([Zurück auf eine ältere Version](#zurück-auf-eine-ältere-version)).

## Zugang zum Image

Ist das Paket öffentlich, braucht es keine Anmeldung:
`docker pull ghcr.io/opa3/filmarr:<version>`.

Lehnt GHCR den Abruf ab (`denied` oder `unauthorized`), ist das Paket nicht öffentlich, etwa in
einem privaten Fork. Dann braucht der Docker-Daemon auf dem Host einen Lese-Zugang, einmalig und
auf dem Host, nicht in der Compose-Datei:

1. Auf GitHub ein Personal Access Token (classic) nur mit dem Recht `read:packages` anlegen.
   GHCR nimmt nur klassische Tokens an. Ablaufdatum notieren.
2. Auf dem Host als der Benutzer, der `docker compose` aufruft:
   `docker login ghcr.io -u <dein GitHub-Name>` und das Token als Passwort eingeben. Docker legt
   es in `~/.docker/config.json` ab.
3. Prüfen: `docker pull ghcr.io/opa3/filmarr:<version>`.

Die Anmeldung gilt für alle Pakete, die das Token lesen darf. Läuft das Token ab, schlägt erst
der nächste `pull` fehl; der laufende Container ist nicht betroffen.

## Compose-Eintrag für YAMS

Alle Schritte vom Eintrag bis zum ersten Gespräch mit Hermes:
[installation.md](installation.md#einrichten-auf-yams). Ohne YAMS:
[installation.md](installation.md#mit-der-beispiel-compose) mit
[`docker/compose.example.yaml`](../docker/compose.example.yaml).

Für `docker-compose.custom.yaml`. Zugangsdaten der Dienste gehören nicht hierher: Sie werden in
der Oberfläche eingetragen.

```yaml
  filmarr:
    image: ghcr.io/opa3/filmarr:0.11.0  # feste Version, nie main
    container_name: filmarr
    environment:
      - PUID=${PUID}
      - PGID=${PGID}
      - TZ=Europe/Berlin
      # Adresse des Reverse-Proxys vor requests.example.com, siehe unten
      # - FORWARDED_ALLOW_IPS=172.18.0.5
    volumes:
      - ${INSTALL_DIRECTORY}/config/filmarr:/config
    ports:
      - "8586:8586"
    security_opt: ["no-new-privileges:true"]
    cap_drop: [ALL]
    cap_add: [CHOWN, DAC_OVERRIDE, SETGID, SETUID]
    restart: unless-stopped
```

- Filmarr bekommt nur `/config`. Einen Medienordner braucht es nicht, es fasst keine
  Mediendateien an.
- Der Container startet als root, gibt `/config` an `PUID:PGID` und läuft dann als dieser
  Benutzer. Die drei Zeilen vor `restart` nehmen ihm alle Rechte, die er dafür nicht braucht
  ([installation.md](installation.md#rechte-des-containers)).
- Der Healthcheck steckt im Image (`/healthz`). Optional: `FILMARR_LOG_LEVEL=DEBUG`,
  `FILMARR_LOG_FORMAT=json`.
- `FORWARDED_ALLOW_IPS`: Hinter dem Reverse-Proxy die Adresse des Proxys eintragen, nie `*`
  (Vorgabe `127.0.0.1`). Erst dann sieht Filmarr `https` und die echte Adresse des
  Browsers ([anmeldung.md](anmeldung.md#hinter-einem-reverse-proxy)). Die Zeile im Beispiel ist
  ein Platzhalter.

Starten und jede Änderung am Eintrag übernehmen: `yams start filmarr`.

Ein Update: Vorher [CHANGELOG.md](../CHANGELOG.md) lesen. Dann die Version im Compose-Eintrag
erhöhen und `yams start filmarr`: Docker lädt die neue Version, weil es sie noch nicht hat, und
ersetzt den Container. Ohne YAMS: `docker compose pull filmarr && docker compose up -d filmarr`.
Die Migrationen laufen beim Start, vorher legt Filmarr eine Kopie der Datenbank an (siehe
unten). Die Einstellungen, Verbindungen und der Verlauf bleiben, sie liegen in `/config`.
Ob es eine neue Version gibt, zeigt Filmarr selbst, wenn man den [Update-Hinweis](updates.md)
einschaltet. In einer Installation von `arr` macht das ein
[Knopf auf der Systemseite](updates.md#per-knopf-installieren-mit-arr), mit Sicherung und Rückweg.

`docker compose` direkt (für `run`, `exec` und `stop` weiter unten) braucht auf YAMS beide
Dateien. Im Installationsordner von YAMS:
`docker compose -f docker-compose.yaml -f docker-compose.custom.yaml <befehl>`.

## Erste Inbetriebnahme

Die ausführliche Fassung für YAMS mit Proxy, Keycloak, Diensten und Hermes steht in
[installation.md](installation.md#einrichten-auf-yams), die Reihenfolge für den ersten
Probebetrieb in [probebetrieb.md](probebetrieb.md).

1. Compose-Eintrag (oben) ergänzen, `yams start filmarr` (ohne YAMS
   `docker compose up -d filmarr`).
2. Den Einrichtungscode aus dem Log holen: `docker logs filmarr 2>&1 | grep "setup code"`,
   Filmarr unter `http://<host>:8586` öffnen und damit den Admin-Zugang anlegen
   ([anmeldung.md](anmeldung.md#erster-start)).
3. Hinter einem Reverse-Proxy `FORWARDED_ALLOW_IPS` setzen und unter Einstellungen → Allgemein
   die „Adresse von Filmarr“ eintragen ([anmeldung.md](anmeldung.md#hinter-einem-reverse-proxy)).
4. Einstellungen → Anmeldung: Keycloak eintragen, testen, die Zuordnung „wer ist Admin“
   anlegen und erst dann einschalten ([anmeldung.md](anmeldung.md#keycloak-einrichten)). Bei
   Bedarf einen API-Key erzeugen.

Dasselbe geht über die API (`/api/docs` nach der Anmeldung).

## Was zum Stand gehört

Alles liegt in `/config`:

| Datei | Inhalt |
| --- | --- |
| `filmarr.db` (mit `-wal` und `-shm`, solange Filmarr läuft) | Datenbank: Einstellungen, Zugänge, Jobs, Verlauf |
| `secret.key` | Schlüssel für die Zugangsdaten in der Datenbank ([einstellungen.md](einstellungen.md#schutz-der-zugangsdaten)) |
| `backups/` | Sicherungen |
| `posters/` | Poster der Titel, beim ersten Bedarf geholt ([abgleich.md](abgleich.md#poster)). Muss nicht gesichert werden, Filmarr holt sie neu |
| `filmarr.lock` | Zeigt, dass Filmarr läuft (siehe unten). Muss nicht gesichert werden |

Den Ordner immer als Ganzes sichern: Datenbank und `secret.key` gehören zusammen. Mediendateien
gehören nicht dazu, Filmarr hat keine.

## Sicherungen

| Art | Datei | Inhalt | Wann | Aufbewahrt |
| --- | --- | --- | --- | --- |
| Täglich | `filmarr-backup-<zeit>-daily.tar` | Datenbank, `secret.key`, `manifest.json` | Job `system.backup`, einmal am Tag | die letzten 7 |
| Von Hand | `filmarr-backup-<zeit>-manual.tar` | wie oben | `POST /api/v1/system/backups` oder `filmarr backup` | bis man sie löscht |
| Vor einer Wiederherstellung | `filmarr-backup-<zeit>-before-restore.tar` | wie oben | jede Wiederherstellung | bis man sie löscht |
| Vor einer Migration | `filmarr-<zeit>-before-<revision>.db` | nur die Datenbank, **ohne** Schlüssel | beim Start, wenn eine neue Version die Datenbank ändert | die letzten 10 |

- Die Datenbank wird über die Online-Sicherung von SQLite kopiert. Das geht im laufenden
  Betrieb und ist auch mitten im Schreiben in sich stimmig.
- Archive enthalten den Schlüssel und damit die Zugangsdaten. Sie sind nur für ihren Besitzer
  lesbar (`600`) und gehören nicht in fremde Hände. Zur Fehlersuche gibt man die `.db`-Kopie vor
  einer Migration weiter, die keine lesbaren Zugangsdaten enthält.
- `manifest.json` nennt Format, Filmarr-Version, Datenbank-Revision und Zeitpunkt.
- Für eine Kopie außerhalb des Hosts reicht es, `/config/backups/` mitzusichern.
- `docker compose exec filmarr filmarr backup` legt im laufenden Betrieb eine Sicherung an,
  `filmarr backups` listet sie. Als root aufgerufen, übergibt der Befehl die neuen Dateien an
  den Besitzer von `/config`.

## Wiederherstellen

Eine Wiederherstellung ersetzt den ganzen Stand: die Datenbank (Einstellungen, Verbindungen,
Konten und Anmeldungen, Verlauf) und, wenn die Sicherung ihn enthält, den Schlüssel. Vorher
sichert Filmarr den aktuellen Stand (`before-restore`), damit sich auch das rückgängig machen
lässt. Ein liegengebliebenes Write-Ahead-Log der alten Datenbank wird gelöscht, damit es nie auf
die eingespielte angewendet wird. Danach bringen die Migrationen die Datenbank auf den Stand der
laufenden Version.

Geprüft wird vorher: Archiv vollständig und ohne fremde Dateien, Format bekannt, Datenbank
unbeschädigt (`PRAGMA integrity_check`), Revision dieser Version bekannt. Eine Sicherung einer
neueren Version wird abgelehnt.

### Auf der Systemseite

1. Unter „Sicherungen“ bei einer Sicherung „Wiederherstellen“ wählen. Eine Sicherung von
   anderswo (etwa von einem anderen Host) kommt mit „Sicherung hochladen“ dazu: Filmarr prüft
   die `.tar` sofort wie oben und legt sie als `filmarr-backup-<zeit>-uploaded.tar` ab, Zeit und
   Version des Stands bleiben im Manifest. Größer als 2 GB geht nicht.
2. Die Bestätigung sagt in einem Satz, was ersetzt wird und von wann der Stand ist. Erst der
   zweite Klick merkt die Sicherung vor (`/config/restore-pending.json`).
3. Kann Filmarr sich selbst neu starten (wie im Image), tut es das sofort, und die Seite lädt neu,
   sobald es zurück ist. Sonst sagt die Karte, dass die Sicherung beim nächsten Start eingespielt
   wird; dann den Container neu starten. „Nicht einspielen“ hebt die Vormerkung auf. Eine
   vorgemerkte Sicherung lässt sich nicht löschen und wird nicht aufgeräumt.
4. Beim Start, nach der Sperre und vor den Migrationen, sichert Filmarr den jetzigen Stand und
   spielt die Sicherung ein. Danach gelten die Konten aus der Sicherung: Wer angemeldet war,
   meldet sich neu an, mit den Zugangsdaten aus der Sicherung.
5. Die Karte zeigt nach dem Start, welche Sicherung eingespielt wurde und unter welchem Namen der
   Stand davor liegt. Verlauf und Benachrichtigungen kennen `system.restored` und
   `system.restore_failed`.

**Absturz mitten im Einspielen.** Die Vormerkung bleibt liegen, bis die Wiederherstellung fertig
ist, und hält fest, welche Sicherung den Stand davor enthält, sobald es sie gibt. Bricht der Start
ab (Container gestoppt, Strom weg), macht der nächste Start dort weiter: Er räumt halbfertige
Dateien weg (`.restore-*` in `/config`, `.tmp-*` und `.upload-*` in `backups/`), sichert nicht
den halb eingespielten Stand ein zweites Mal und spielt die Sicherung neu ein. Datenbank und
Schlüssel werden jeweils in einem Schritt ersetzt. Zeigt sich die Sicherung beim Start als
unbrauchbar (gelöscht, beschädigt, von einer neueren Version), verwirft Filmarr die Vormerkung,
startet mit dem Stand, den es hatte, und meldet `system.restore_failed`.

### Auf der Kommandozeile

Mit gestopptem Filmarr:

```sh
docker compose stop filmarr
docker compose run --rm filmarr filmarr backups
docker compose run --rm filmarr filmarr restore filmarr-backup-20261209-030000-daily.tar
docker compose start filmarr
```

`filmarr restore` nimmt einen Namen aus `/config/backups` oder einen Pfad zu einer Datei im
Container. Läuft Filmarr noch, bricht der Befehl ab: Filmarr hält beim Laufen eine Sperre auf
`/config/filmarr.lock`, und ein zweites Filmarr auf demselben `/config` startet aus demselben
Grund nicht. Eine auf der Systemseite vorgemerkte Wiederherstellung entfällt dabei.

### Umzug auf einen neuen Host

Ein Umzug ist eine Wiederherstellung mit demselben Paket auf dem neuen Host:

1. Auf dem alten Host unter System → Sicherungen „Jetzt sichern“ und die neue Sicherung
   herunterladen. Das können nur Admins; die Datei enthält den Schlüssel und damit alle
   Zugangsdaten und gehört nicht in fremde Hände.
2. Auf dem neuen Host Filmarr in derselben oder einer neueren Version starten und wie unter
   „Erste Inbetriebnahme“ mit dem Einrichtungscode ein Admin-Konto anlegen. Es dient nur dem
   Hochladen und ist nach der Wiederherstellung weg.
3. Dort „Sicherung hochladen“ und „Wiederherstellen“. Filmarr startet neu und hat danach den Stand
   des alten Hosts, mit Verbindungen, Konten und Keycloak. Anmelden mit den Zugangsdaten vom alten
   Host.
4. Den alten Filmarr stoppen: Zwei Filmarr an denselben Diensten gleichen beide ab und greifen
   beide ein.
5. Hat der neue Host eine andere Adresse, unter Einstellungen → Allgemein die „Adresse von
   Filmarr“ und in Keycloak die Weiterleitungs-URL anpassen; geänderte Adressen der Dienste unter
   Verbindungen.

Ohne Oberfläche geht es auch: die `.tar` nach `/config/backups/` des neuen Hosts kopieren und dort
`filmarr restore <name>` wie oben aufrufen. Oder den ganzen Ordner `/config` bei gestopptem
Filmarr kopieren.

## Neustart aus der Oberfläche

„Jetzt neu starten“ auf der Systemseite, also `POST /api/v1/system/restart` (nur Admins), beendet
Filmarr wie ein `docker stop` (laufende Jobs bekommen 5 Sekunden) und startet es im selben
Prozess neu: Der Container läuft weiter, `restart:` im Compose-Eintrag spielt keine Rolle, und
wer angemeldet war, bleibt es. Der Verlauf zeigt `system.restart` mit dem Namen der Person.

Das geht nur, wenn Filmarr mit `filmarr` beziehungsweise `filmarr serve` läuft, wie im Image.
Sonst (Entwicklung mit `uvicorn --factory`) antwortet die API 409, und
`GET /api/v1/system/status` meldet `can_restart: false`.

## Zurück auf eine ältere Version

Eine neue Version migriert die Datenbank beim Start und legt vorher die `.db`-Kopie an. Eine
ältere Version kann eine migrierte Datenbank nicht öffnen und startet nicht: Das Log nennt die
unbekannte Revision. So geht es zurück:

1. Container stoppen.
2. Im Compose-Eintrag die vorige Image-Version eintragen.
3. Die Sicherung von vor dem Update einspielen, mit der **vorigen** Version:
   `docker compose run --rm filmarr filmarr restore filmarr-<zeit>-before-<revision>.db`
   (oder ein Archiv von vor dem Update).
4. Container starten.

Was zwischen Update und Rückweg geschah, fehlt danach in der Datenbank von Filmarr. In den
Diensten selbst ändert das nichts.

## Meldungen der Dienste und Speicherplatz

Die Systemseite zeigt unter den Verbindungen zwei Karten:

- **Meldungen der Dienste:** alles, was Radarr, Sonarr, Prowlarr und Bazarr in ihrer eigenen
  Prüfung melden (dort System → Status), mit Stufe, Text in den Worten des Dienstes und dem Link
  „Mehr dazu“ ins Wiki, wo der Dienst einen nennt. Auch Hinweise wie „New update is available“,
  die nie ein Eingriff werden. Dienste ohne Meldung stehen in einer Zeile darunter. Ein Dienst,
  der nicht geantwortet hat, steht mit dem Grund da.
- **Speicherplatz:** jeder Wurzelordner von Radarr und Sonarr und der Download-Ordner von SABnzbd
  und qBittorrent, mit freiem Platz und einem Balken für den belegten Teil. Radarr nennt die
  Größe eines Wurzelordners nicht; Filmarr nimmt die des Laufwerks, auf dem er liegt
  (`/api/v3/diskspace`). SABnzbd zählt den Ordner mit weniger freiem Platz (Download- oder
  Zielordner), qBittorrent nennt keine Größe, dort fehlt der Balken. Weniger frei als die Grenze
  unter Einstellungen → Eingriffe (Vorgabe 50 GB) färbt den Balken als Warnung.

Gelesen wird nicht beim Öffnen der Seite, sondern im Lauf `problems.services` alle zehn Minuten,
der auch die Eingriffe findet ([eingriffe.md](eingriffe.md#erkennen)). So fragt Filmarr keinen
Dienst zweimal. „Jetzt prüfen“ startet einen Lauf sofort. Der letzte Lauf liegt nur im Speicher:
Nach einem Start sind die Karten leer, bis der erste Lauf (kurz nach dem Start) fertig ist.

## Einrichtung prüfen

Die Karte **Einrichtung prüfen** oben auf der Systemseite („Jetzt prüfen“, `POST
/api/v1/system/setup-check`) fragt alle Dienste noch einmal und sagt, was nicht zusammenpasst.
Sie lohnt sich nach der ersten Einrichtung und nach jeder Änderung an Radarr, Sonarr oder den
Download-Clients. Sie liest nur und ändert nichts, auch nichts in den Clients. Jede Zeile ist
in Ordnung, eine Warnung oder ein Fehler, mit einem Satz und, wo es geht, einem Hinweis, was zu
tun ist; was sich nicht prüfen ließ, steht als „Nicht geprüft“ mit dem Grund da. Das Ergebnis
bleibt bis zum nächsten Neustart; die Karte zeigt es beim Öffnen wieder an. Die Prüfung dauert
bis zu einer Minute.

- **Verbindungen:** jeder Dienst wird einzeln gefragt, alle gleichzeitig (Antwort und
  API-Key). Radarr oder Sonarr müssen verbunden sein (sonst Fehler), ein Download-Client sollte
  es sein (sonst Warnung); Seerr, Jellyfin, Bazarr und Prowlarr sind freiwillig und stehen ohne
  Verbindung als „Nicht geprüft“. Ein Client ohne Netz (VPN unten, kein Newsserver) wird
  genannt, ebenso Zugangsdaten, die nicht mehr zum Schlüssel passen.
- **Download-Clients und Kategorien:** Filmarr fragt Radarr und Sonarr, welche Clients sie
  eingetragen haben, und prüft je Eintrag: Hat er eine Kategorie? Ist es nicht die eines
  anderen Programms (`audioarr`, `lidarr`, `readarr` und ähnliche)? Benutzen Radarr und Sonarr
  nicht dieselbe (sonst sieht jedes die Downloads des anderen als unbekannt)? Ist der Client
  auch bei Filmarr verbunden, und kennt Filmarr ihn überhaupt (Transmission nicht)? Dazu, ob
  die Kategorien in Filmarrs eigener Auswahl (Einstellungen → Verbindungen) zu denen von Radarr
  und Sonarr passen. Was Radarr und Sonarr selbst über ihre Clients melden
  (`DownloadClientCheck`, `DownloadClientStatusCheck`,
  `DownloadClientRemovesCompletedDownloadsCheck`), steht in ihren Worten dabei.
- **Fremde Downloads in der Kategorie:** Diese Zeile findet zum Beispiel Hörbücher von AudioARR,
  die in der Kategorie `radarr` liegen. Filmarr liest die Warteschlange von Radarr und Sonarr
  (bis zu 2000 Einträge) und zählt je Client die Downloads, die sie keinem Film und keiner Serie
  zuordnen können: „In der Kategorie ‚radarr‘ von qBittorrent liegen 8 von 10 Downloads, die
  Radarr keinem Film zuordnen kann“, mit bis zu fünf Namen. Meist gehören sie einer anderen
  Anwendung im selben Client oder sind von Hand hinzugefügt. Abhilfe: im Client in eine eigene
  Kategorie verschieben. Filmarr verschiebt und löscht davon nichts, und bei den Eingriffen
  gehört dazu kein „Download entfernen“, das die Dateien löscht.
- **Ordner:** Radarr und Sonarr erreichen ihre Stammordner (sonst Fehler mit den Pfaden),
  haben mindestens so viel Platz frei wie unter Einstellungen → Eingriffe eingestellt
  (Vorgabe 50 GB, 0 schaltet die Warnung aus) und melden nichts zu Ordnern und
  Pfadzuordnungen (`RootFolderCheck`, `DownloadClientRootFolderCheck`,
  `RemotePathMappingCheck`, `MountCheck`, `DownloadClientSortingCheck`, in ihren Worten). Der
  Platz, wo SABnzbd und qBittorrent laden, wird mitgeprüft.

Nicht geprüft wird, ob Jellyfin dieselben Ordner sieht wie Radarr und Sonarr: Dort heißen sie
meist anders (`/data/movies` gegen `/movies`), sodass ein Vergleich oft falschen Alarm gäbe.
Die Meldungen der Dienste (`UpdateCheck` und die übrigen) bleiben auf der Karte „Meldungen der
Dienste“.

## API der Systemseite

Alles nur für Admins. Die Seite „System“ der Oberfläche benutzt diese Aufrufe; Jobs und
wiederkehrende Aufgaben stehen in [jobs.md](jobs.md#verwalten).

| Aufruf | Zweck |
| --- | --- |
| `GET /api/v1/system/status` | Version, Datenbank-Revision, Start, Laufzeit, `can_restart`, `pending_restore` (vorgemerkte Sicherung) und `restored` (was der letzte Start eingespielt hat, oder der Fehler) |
| `GET /api/v1/system/services` | Was die Dienste über sich melden, wie im letzten Lauf von `problems.services` gelesen: je Dienst `health` (Quelle, Stufe `ok`/`notice`/`warning`/`error`, Text, `wiki_url`) und `space` (Pfad, frei, Größe, erreichbar, `low`), oder `error`; dazu `read_at`, `checking`, `low_space_gb`. Fragt keinen Dienst |
| `POST /api/v1/system/services/check` | Die Dienste jetzt fragen (202), ein Lauf `problems.services` |
| `GET /api/v1/system/setup-check` | Das Ergebnis der letzten Einrichtungsprüfung seit dem Start, oder `null`; fragt keinen Dienst |
| `POST /api/v1/system/setup-check` | Die Einrichtung jetzt prüfen (200, dauert bis zu einer Minute), ändert nichts: `status` (der schlechteste Wert), `checked_at` und `findings` mit `id`, `area` (`connections`, `categories`, `paths`), `subject`, `status` (`ok`, `warning`, `error`, `skipped`), `message`, `hint`, `link`, `examples` |
| `POST /api/v1/system/restart` | Neu starten (202), Verlauf `system.restart`; 409, wenn Filmarr nicht über `filmarr serve` läuft |
| `GET /api/v1/system/backups` | Sicherungen, neueste zuerst: Name, Art (`full` oder `database`), Anlass, Größe, Version, Revision, mit Schlüssel |
| `POST /api/v1/system/backups` | Sicherung jetzt (201), Verlauf `system.backup` |
| `GET /api/v1/system/backups/{name}` | Datei herunterladen |
| `DELETE /api/v1/system/backups/{name}` | Sicherung löschen (204), Verlauf `system.backup_deleted`; 409 für die vorgemerkte |
| `POST /api/v1/system/backups/upload` | Sicherung hochladen (201): die `.tar` als Rumpf (`application/octet-stream`), `X-Backup-Filename` nennt sie in Meldungen. Geprüft wie bei einer Wiederherstellung, Verlauf `system.backup_uploaded`; 422 für keine oder eine beschädigte Sicherung, 409 für eine neuere Version, 413 über 2 GB |
| `POST /api/v1/system/backups/{name}/restore` | Für den nächsten Start vormerken (202), mit `?restart=true` gleich neu starten, wo Filmarr das kann (`restarting` in der Antwort). Verlauf `system.restore_planned`; 404 unbekannt, 409 nicht verwendbar |
| `DELETE /api/v1/system/restore` | Vormerkung aufheben (204), Verlauf `system.restore_cancelled`; 404, wenn keine da ist |
| `GET /api/v1/system/logs` | Protokollzeilen seit dem Start, älteste zuerst; `level` (`DEBUG` bis `ERROR`), `after` (nur neuere als diese `id`), `limit` (bis 1000) |
| `GET /api/v1/events` | Verlauf ([architektur.md](architektur.md#verlauf)) |

Die Aufrufe zu Sicherungen (`/system/backups…`, `/system/restore`) brauchen eine Anmeldung, der
API-Key genügt nicht: Eine Sicherung enthält alle Zugangsdaten.

Das Protokoll der API hält die letzten 2000 Zeilen seit dem Start im Speicher. Geheimnisse sind
wie im Container-Log maskiert, Anfragen (`uvicorn.access`) fehlen. Das ganze Log bleibt
`docker logs filmarr`.

`/healthz` bleibt offen und schlank: nur ob Filmarr und die Datenbank antworten. Dafür sind der
Healthcheck des Images und Erreichbarkeitsprüfungen da.

## Überwachung

**Healthcheck.** Das Image prüft sich selbst: `HEALTHCHECK` ruft alle 30 Sekunden
`python -m filmarr.healthcheck` auf, das `/healthz` fragt (Filmarr und Datenbank antworten). Nach
dem Start hat Filmarr 30 Sekunden, dann gelten drei Fehlschläge als `unhealthy`. `docker ps`
zeigt den Zustand, und der Start-Test der CI wartet auf `healthy`.

**Metriken für Prometheus.** `GET /metrics` liefert das Textformat von Prometheus. Es liegt wie
`/healthz` außerhalb von `/api` und antwortet nur mit dem API-Key (Einstellungen → Anmeldung),
als `Authorization: Bearer <key>` oder `X-Api-Key`; sonst 401, auch mit einer Anmeldung im
Browser. Ein Abruf fragt keinen Dienst: Zahlen kommen aus der Datenbank, was die Dienste über sich
sagen aus dem letzten Lauf von `problems.services`.

```yaml
scrape_configs:
  - job_name: filmarr
    authorization:
      credentials: "<API-Key>"
    static_configs:
      - targets: ["filmarr:8586"]
```

| Metrik | Inhalt |
| --- | --- |
| `filmarr_info{version}`, `filmarr_uptime_seconds` | Version, Sekunden seit dem Start |
| `filmarr_jobs{status}` | Jobs je Status; erledigte werden nach einigen Tagen aufgeräumt |
| `filmarr_jobs_failed{kind}` | Fehlgeschlagene Jobs je Art, solange sie aufbewahrt werden |
| `filmarr_schedule_enabled{schedule}`, `filmarr_schedule_last_run_timestamp_seconds{schedule}` | Wiederkehrende Aufgaben: eingeschaltet, zuletzt gestartet |
| `filmarr_sync_last_run_timestamp_seconds{source}`, `filmarr_sync_last_ok_timestamp_seconds{source}`, `filmarr_sync_failures{source}` | Abgleich je Quelle (`radarr.queue`, `seerr.requests` …): zuletzt gelesen, zuletzt ohne Fehler, Fehler in Folge |
| `filmarr_problems{kind,state}` | Eingriffe, die auf jemanden warten, je Art: `open` oder `snoozed` |
| `filmarr_connection_up{service}`, `filmarr_connection_state{service,state}`, `filmarr_connection_failures{service}`, `filmarr_connection_last_ok_timestamp_seconds{service}`, `filmarr_webhook_last_timestamp_seconds{service}` | Eingeschaltete Verbindungen: letzte Prüfung, Fehler in Folge, letzter Webhook |
| `filmarr_services_read_timestamp_seconds`, `filmarr_service_answered{service}`, `filmarr_service_health_messages{service,level}`, `filmarr_disk_free_bytes{service,path}`, `filmarr_disk_total_bytes{service,path}` | Was die Dienste im letzten Lauf gemeldet haben: geantwortet, Meldungen je Stufe, Platz je Wurzelordner und Download-Ordner (`path` leer bei einem Download-Client). Fehlt bis zum ersten Lauf nach dem Start |
| `filmarr_live_connections` | Offene Live-Verbindungen von Browser-Tabs |
| `filmarr_last_backup_timestamp_seconds` | Neueste vollständige Sicherung |

In den Metriken stehen keine Titel, keine Namen von Personen, keine Namen von Verbindungen und
keine Fehlertexte, nur Arten, Zustände, Quellen und Ordner.

Beispiele für Alarme:

- `filmarr_connection_up == 0` länger als 15 Minuten: ein Dienst ist weg.
- `filmarr_sync_failures > 3`: eine Quelle des Abgleichs liest seit Längerem nicht.
- `time() - filmarr_last_backup_timestamp_seconds > 2 * 86400`: seit zwei Tagen keine Sicherung.
- `filmarr_disk_free_bytes < 50e9`: der Platz wird knapp.

## Für den Probebetrieb offen

- Der Abruf des Image `ghcr.io/opa3/filmarr` auf YAMS (zeigt der erste `pull`).
- Start auf YAMS mit `PUID`/`PGID` der anderen Dienste und dem Ordner unter
  `${INSTALL_DIRECTORY}/config/filmarr`.
- Der Neustart aus der Oberfläche im Container auf YAMS (im Start-Test der CI läuft er).
- Eine Wiederherstellung mit einer echten Sicherung von YAMS, einmal auf der Systemseite (Hochladen
  hinter dem Proxy, Neustart, danach anmelden über Keycloak) und einmal auf der Kommandozeile.
- Die Meldungen und der Speicherplatz mit echten Diensten: ob Radarrs `diskspace` die
  Wurzelordner richtig zuordnet (Pfade im Container von Radarr), ob SABnzbd `diskspacetotal1/2`
  liefert, und wie viele Hinweise im Alltag dort stehen.
- Wenn ein Prometheus (oder ein anderer Scraper) läuft: `/metrics` mit dem API-Key
  abrufen lassen.
