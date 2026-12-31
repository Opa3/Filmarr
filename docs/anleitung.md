# Anleitung: Filmarr einrichten und benutzen

Diese Seite ist der Einstieg für alle, die Filmarr betreiben. Sie führt in der richtigen
Reihenfolge durch das Einrichten und erklärt dann, wofür jede Seite da ist und wie man mit
Hermes über Filmarr spricht. Die Einzelheiten stehen in den verlinkten Seiten.

## Was Filmarr macht

Filmarr ist die Leitstelle zwischen Hermes und den Diensten für Filme und Serien: Seerr, Radarr,
Sonarr, Prowlarr, SABnzbd, qBittorrent, Bazarr und Jellyfin. Es verfolgt jeden Titel vom Wunsch
in Seerr bis Jellyfin, merkt von selbst, wo etwas hängt, und bietet an, was man dagegen tun kann.
Gewünscht wird weiter in Seerr oder im Chat mit Hermes; Filmarr hat kein eigenes Wunsch-Portal.
Ohne einen Klick von dir ändert Filmarr nichts in den Diensten.

## Einrichten

### 1. Container starten

1. Das Image ist `ghcr.io/opa3/filmarr`. Lehnt GHCR den Abruf ab:
   [betrieb.md](betrieb.md#zugang-zum-image). Ohne YAMS:
   [installation.md](installation.md#mit-der-beispiel-compose).
2. Im Installationsordner von YAMS die Datei `docker-compose.custom.yaml` öffnen und den
   Eintrag unter `services:` einfügen, eingerückt wie die anderen Dienste dort:

   ```yaml
   services:
     # … andere eigene Dienste, etwa audioarr …
     filmarr:
       image: ghcr.io/opa3/filmarr:0.11.0
       container_name: filmarr
       environment:
         - PUID=${PUID}
         - PGID=${PGID}
         - TZ=Europe/Berlin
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

   Was die Zeilen bedeuten:

   | Zeile | Bedeutung |
   | --- | --- |
   | `image` | Das Image mit fester Version. Für ein Update nur diese Nummer erhöhen. Nie `main`; [`latest`](betrieb.md#latest-statt-fester-version) geht, wenn immer das neueste Release laufen soll. |
   | `container_name` | Unter diesem Namen erreichen die anderen Container Filmarr, etwa als `http://filmarr:8586` für die Webhooks von Radarr. |
   | `PUID`, `PGID` | Benutzer und Gruppe aus der `.env` von YAMS, wie bei den anderen Diensten. Ihnen gehört der Ordner `/config`. |
   | `TZ` | Zeitzone für Zeiten in der Oberfläche, im Protokoll und für die tägliche Sicherung. |
   | `FORWARDED_ALLOW_IPS` | Wahlweise, siehe Schritt 3: Adresse des Reverse-Proxys, nie `*`. Erst dann sieht Filmarr `https` und die echte Adresse des Browsers. Ohne geht die Anmeldung auch. |
   | `volumes` | Der einzige Ordner, den Filmarr braucht: Datenbank, Schlüssel für die Zugangsdaten, Sicherungen. Einen Medienordner braucht es nicht, Filmarr fasst keine Dateien an. |
   | `ports` | Filmarr im Heimnetz unter `http://<YAMS>:8586`, für den ersten Start und als Ziel des Reverse-Proxys. |
   | `security_opt`, `cap_drop`, `cap_add` | Nehmen dem Container alle Rechte, die Filmarr nicht braucht. |
   | `restart` | Startet Filmarr nach einem Neustart des Rechners wieder. |

   Zugangsdaten der Dienste gehören nicht in diese Datei, sie kommen in die Oberfläche.
3. `yams start filmarr`. Nach einer halben Minute zeigt `docker ps` den Container als `healthy`.

### 2. Erster Start

1. Den Einrichtungscode holen: `docker logs filmarr 2>&1 | grep "setup code"`.
2. `http://<YAMS>:8586` öffnen und mit dem Code einen lokalen Admin anlegen. Dieser Zugang bleibt
   dein Notzugang, auch wenn später Keycloak die Anmeldung übernimmt.

### 3. Von außen erreichbar: `requests.example.com`

`requests.example.com` steht hier und auf den folgenden Seiten für deine eigene Adresse.

1. Im Reverse-Proxy den Host `requests.example.com` mit HTTPS auf `filmarr:8586` zeigen lassen,
   ohne vorgeschaltete Anmeldung (Filmarr meldet selbst an, und Hermes und die Webhooks kämen
   sonst nicht durch).
2. In Filmarr unter **Einstellungen → Allgemein** die Adresse `https://requests.example.com`
   eintragen. Sie steht in jedem Link, den Filmarr nach außen gibt.
3. Wahlweise `FORWARDED_ALLOW_IPS` im Compose-Eintrag auf die Adresse des Proxys setzen (nie auf
   `*`) und `yams start filmarr`: dann sieht Filmarr die echte Adresse des Browsers. Ohne geht die
   Anmeldung auch ([anmeldung.md](anmeldung.md#hinter-einem-reverse-proxy)).

### 4. Anmeldung über Keycloak

1. In Keycloak einen eigenen Client `filmarr` anlegen: Client authentication an, nur „Standard
   flow“, Redirect-URI `https://requests.example.com/api/v1/auth/oidc/callback`, Post-Logout
   `https://requests.example.com/login`, Mapper „groups“ wie bei AudioARR.
2. In Filmarr unter **Einstellungen → Anmeldung** Aussteller, Client-ID und Secret eintragen,
   „Verbindung testen“, unter „Wer darf herein?“ eine Zeile der Art **Gruppe** mit deiner
   Admin-Rolle und der Rolle **Admin** anlegen, Keycloak einschalten, speichern.
3. Wahlweise: eine weitere Zeile mit der Rolle **Leser**, etwa für die
   Gruppe der Familie. Leser sehen Übersicht, Titel, Anfragen, Kalender, Aktivität, Eingriffe,
   Untertitel und Statistik, ändern aber nichts; Wiedergaben, Aufräumen, System und
   Einstellungen sehen sie nicht ([personen.md](personen.md#leser)).

Die Tabelle mit allen Feldern: [installation.md](installation.md#4-anmeldung-über-keycloak).

### 5. Die Dienste verbinden

Unter **Einstellungen → Verbindungen** je Dienst „Einrichten“: Adresse im Netz von YAMS (etwa
`http://radarr:7878`), API-Key, „Verbindung testen“, speichern. Solange noch keine Verbindung
besteht, führt ein Assistent der Reihe nach durch alle Dienste.

- **Seerr:** vorher in Seerr unter Einstellungen → Netzwerk den CSRF-Schutz ausschalten, sonst
  lehnt Seerr alle Änderungen von außen ab.
- **Webhooks** für Radarr, Sonarr und Seerr per Knopf eintragen, mit der Adresse
  `http://filmarr:8586`. Sie machen Filmarr schneller; ohne sie findet der Abgleich dasselbe ein
  paar Minuten später.
- **SABnzbd und qBittorrent:** Kategorien leer lassen. Dann fasst Filmarr nur die Downloads von
  Radarr und Sonarr an und lässt die von AudioARR in Ruhe.
- **Jellyfin-Plugin „Webhook“** ist freiwillig; die Karte von Jellyfin zeigt, was dort
  einzutragen ist.

Wo der API-Key jedes Dienstes steht:
[installation.md](installation.md#5-die-dienste-verbinden). Danach liest Filmarr alles ein; je
nach Bibliothek dauert das ein paar Minuten, und „Filme & Serien“ füllt sich dabei.

Danach auf **System → Einrichtung prüfen** „Jetzt prüfen“ drücken. Die Karte fragt alle Dienste
noch einmal und zeigt rot, was nicht passt: eine Verbindung, die nicht antwortet, Radarr und
Sonarr mit derselben Kategorie, ein Stammordner, den Radarr nicht erreicht, und Downloads in der
Kategorie von Radarr, die Radarr keinem Film zuordnen kann (etwa Hörbücher von AudioARR, die dort
gelandet sind). Sie ändert nichts ([betrieb.md](betrieb.md#einrichtung-prüfen)).

### 6. Hermes anschließen

1. In Seerr ein Konto für Hermes mit dem Recht „Anfragen“ anlegen (oder dein eigenes nehmen).
2. In Filmarr unter **Einstellungen → Hermes**: „Werkzeuge für den Agenten bereitstellen“
   einschalten, Sprache wählen, das Seerr-Konto wählen, **Token erzeugen** und den Eintrag für
   `config.yaml` kopieren. Das Token wird nur einmal angezeigt.
3. In Hermes unter `~/.hermes/config.yaml` bei `mcp_servers` neben `audioarr` eintragen:

   ```yaml
     filmarr:
       url: "https://requests.example.com/mcp"
       headers:
         Authorization: "Bearer <TOKEN VON FILMARR>"
   ```

4. Den Skill [hermes/SKILL.md](hermes/SKILL.md) nach `~/.hermes/skills/media/filmarr/SKILL.md`
   legen, den gemeinsamen Skill [hermes/medien/SKILL.md](hermes/medien/SKILL.md) nach
   `~/.hermes/skills/media/medien/SKILL.md` (er entscheidet, ob Film, Serie oder Hörbuch gemeint
   ist), und in Matrix `/reset` schicken.
5. Für Rückmeldungen (Hermes meldet sich, wenn etwas ankommt oder hängt) die Route `filmarr` in
   Hermes anlegen und ihre Adresse in Filmarr eintragen, dann „Rückmeldung testen“:
   [hermes.md](hermes.md#rückmeldungen-route-in-hermes-adresse-in-filmarr).

### 7. Benachrichtigungen (wahlweise)

Unter **Einstellungen → Benachrichtigungen** einen Kanal anlegen (Web-Push, E-Mail, Matrix, ntfy
oder Webhook), mit „Test“ prüfen und wählen, worüber er Bescheid gibt. Für Web-Push auf dem
iPhone Filmarr zuerst über „Teilen → Zum Home-Bildschirm“ als App ablegen. Weiter unten lässt
sich die **Wochenübersicht** einschalten: einmal pro Woche zu Tag und Uhrzeit deiner Wahl, was
in Jellyfin ankam, was hängt und was auf dich wartet.

### 8. Qualitätsregeln (wahlweise)

Standardmäßig aus; ohne sie ändert Filmarr in Radarr, Sonarr und Bazarr nichts. Unter
**Einstellungen → Qualität** stellst du ein, was du willst (etwa höchstens 1080p, ein Film nicht
über 15 GB, Ton Deutsch und Englisch, sonst Englisch, dazu Untertitel), schaltest „Qualitätsregeln
anwenden“ ein, speicherst und drückst **Jetzt abgleichen**. Filmarr legt dann das Profil „Filmarr“
in den drei Diensten an. **Auf Titel anwenden …** stellt vorhandene Filme und Serien darauf um,
mit Nachfrage. Damit auch neue Titel es bekommen, in Seerr bei den Servern das Standardprofil
„Filmarr“ wählen. Empfohlen: in Radarr und Sonarr unter Einstellungen → Medienverwaltung „Propers
und Repacks“ auf „Do Not Prefer“ stellen, sonst geht eine Repack-Fassung vor der Sprache (Filmarr
ändert diese Einstellung nicht, sie gilt für alle Profile). Wie die Regeln wirken:
[qualitaet.md](qualitaet.md).

### 9. Große Dateien verkleinern (wahlweise)

Standardmäßig aus. Wer kein 4K braucht, lässt Tdarr große Filme und Folgen auf höchstens 1080p
umrechnen; das Original wird erst ersetzt, wenn die neue Datei geprüft ist. Dafür braucht es
Tdarr, am besten mit Grafikkarte, und unter **Einstellungen → Verkleinern** den Schalter. Erst an
ein paar Filmen ausprobieren, dann die Automatik einschalten: neue Downloads gleich nach dem
Import, Torrents nach der Seedzeit, der Bestand nachts und nie, während jemand schaut. Alle
Schritte: [verkleinern.md](verkleinern.md).

## Im Alltag

Beim ersten Öffnen nach dem Einrichten bietet Filmarr einen kurzen Rundgang an; neu starten
lässt er sich im Kontomenü unten links. Alle Seiten aktualisieren sich von
selbst.

| Seite | Wofür |
| --- | --- |
| **Gesamtübersicht** | Nur wenn eingeschaltet (**Einstellungen → Verbindungen**, ganz unten): was in Filmarr **und**, mit der Verbindung zu AudioARR, in AudioARR hängt, lädt und neu ist, in drei Spalten. Ein Klick führt in die App, aus der die Zeile kommt. Der Schalter gilt je App getrennt, voreingestellt ist aus. |
| **Übersicht** | Was gerade lädt, was hängt, was zuletzt angekommen ist und die Eingriffe, die am längsten warten; dazu, wer gerade etwas schaut. |
| **Eingriffe** | Alles, was ohne dich nicht weitergeht: ein hängender Import, ein fehlgeschlagener oder stehender Download, „nichts gefunden“, eine Anfrage, die auf Freigabe wartet, ein in Seerr gemeldetes Problem, fehlende Untertitel, ein gestörter Dienst. Jede Karte sagt den Grund in einem Satz und hat bis zu drei Knöpfe, deren Aufschrift die Folge sagt; der Rest steht unter „…“. Ein Eingriff verschwindet von selbst, wenn die Ursache weg ist. Zurückstellen schiebt ihn auf, Übergehen blendet ihn aus. Mehrere auf einmal: Karten ankreuzen („Alle sichtbaren auswählen“), dann eine Antwort für alle wählen, etwa „Import neu versuchen“ oder „Übergehen“; „Nur unbekannte Downloads“ zeigt, was Radarr oder Sonarr keinem Titel zuordnen können. Downloads wegnehmen fragt vorher noch einmal. Meldet jemand in Seerr, dass etwa der Ton fehlt, löscht „Löschen und neu suchen“ die kaputte Datei, sperrt ihr Release und lässt ein anderes suchen; vorher siehst du, welche Datei geht. Die Zahl in der Seitenleiste zeigt, wie viele offen sind. Ab wann etwas ein Eingriff ist: **Einstellungen → Eingriffe**. Dort lässt sich auch einschalten, dass Filmarr einen Download, der zu lange steht, von selbst entfernt, sperrt und neu suchen lässt (aus, bis du es einschaltest); du bekommst dann eine Meldung. |
| **Anfragen** | Die Wünsche aus Seerr mit ihrem Stand; wartende freigeben oder mit Grund ablehnen. |
| **Filme & Serien** | Der ganze Bestand mit Suche und Filtern. Die Seite eines Titels zeigt die Spur vom Wunsch bis zu den Untertiteln, Staffeln und Folgen, Downloads, Verlauf und wer ihn gesehen hat. Dort lässt sich ein Titel auch löschen, nur mit Nachfrage und Bestätigungscode. |
| **Kalender** | Was wann erscheint (Kino, digital, Disc, neue Folgen) und ob es schon lädt oder da ist. |
| **Untertitel** | Wo Untertitel fehlen und seit wann, wie es den Anbietern von Bazarr geht; Suche anstoßen oder einen Treffer von Hand wählen. |
| **Wiedergaben** | Wer wann was geschaut hat, mit Filtern nach Person, Zeitraum und Art. Daneben **„Nicht mehr angeschaut“**: was seit einer frei wählbaren Zeit niemand mehr geschaut hat, mit Größe und Summe des Platzes, Serien auch je Staffel. Die Filter stehen in der Adresse, eine Ansicht lässt sich als Lesezeichen merken. |
| **Aktivität** | Queue und Verlauf aller Titel. Dazwischen steht für Admins die **Sperrliste**: Releases, die Radarr und Sonarr nicht noch einmal laden, etwa nach „Sperren und neu suchen“. „Freigeben“ nimmt eins wieder herunter; gesucht wird dabei nicht. |
| **Aufräumen** | Vorschläge, was Platz freigeben könnte: lange nicht oder nie angeschaut, oder groß und eine Weile nicht geschaut; Serien ganz oder je gesehener Staffel. Jeder Vorschlag sagt warum, wie viel frei würde und wer ihn gewünscht hat. Übergehen (kommt erst wieder, wenn sich etwas ändert) oder nach Nachfrage mit den Dateien löschen, auch einzelne Staffeln. Von selbst wird nichts gelöscht. Seedende Torrents halten den Platz, bis sie entfernt sind. Die Schwellen: **Einstellungen → Aufräumen**. |
| **Statistik** | Übersicht: Bestand, Downloads, Anfragen und Wiedergaben. Für Admins dazu **Personen** (Schauzeit, Daten, direkt oder umgerechnet, Platz je Person) und **Technik** (Upload und Download, Indexer-Qualität, Speicher-Verlauf) ([statistik.md](statistik.md)). |
| **Verkleinern** | Nur wenn eingeschaltet: was Tdarr gerade umrechnet, wie viel Platz gewonnen ist, was offen ist und was ausgelassen wurde; unter **Statistik** die Ersparnis im Verlauf und je Film ([verkleinern.md](verkleinern.md)). |
| **System** | Updates ([updates.md](updates.md)), Meldungen und Speicherplatz der Dienste, Sicherungen, Aufgaben, Protokoll, Neustart. |
| **Einstellungen** | Allgemein, Verbindungen, Anmeldung, Personen, Benachrichtigungen, Eingriffe, Qualität, Verkleinern, Hermes, Wiedergaben, Aufräumen. Unter **Qualität** legst du fest, wie scharf, wie groß und in welcher Sprache Filme und Serien sein sollen (Standard: aus). Unter **Personen** fasst Filmarr die Konten einer Person in Seerr, Jellyfin, Keycloak und im Chat zusammen und schlägt vor, was zusammengehört; Anfragen und Wiedergaben zeigen dann ihren Namen. Das Suchfeld über den Reitern findet jede Einstellung („Kategorie“, „Qualität“) und springt hin; auf Wunsch sucht es auch in den Einstellungen von AudioARR ([einstellungen.md](einstellungen.md#suche-in-den-einstellungen)). |

## Mit Hermes sprechen

Hermes nimmt Filmarr für Filme und Serien und AudioARR für Hörbücher. Sagst du nicht, was du
meinst („Hol mir Dune“), sucht er in beiden und fragt nur dann nach, ob du den Film oder das
Hörbuch meinst, wenn beides passt und beides noch angefragt werden kann
([hermes.md](hermes.md#gemeinsamer-skill-für-filme-serien-und-hörbücher)). Ein paar Beispiele für
Matrix:

- „Such mir Dune Teil zwei.“ Hermes zeigt die Treffer und fragt, bevor er etwas anfragt.
- „Fordere Severance an, alle Staffeln.“ Die Anfrage landet in Seerr unter dem Konto aus
  Schritt 6.
- „Wie weit ist Dune?“, „Was lädt gerade?“, „Was ist diese Woche neu?“, „Was kommt nächste
  Woche?“
- Kommt ein Titel in Jellyfin an oder hängt er, meldet sich Hermes von selbst (Rückmeldungen).

**Eingriffe über Hermes:** Unter Einstellungen → Hermes gibt es zwei Schalter,
beide aus. „Eingriffe über den Agenten erlauben“ lässt Hermes fragen „Was wartet auf mich?“,
dir die Möglichkeiten eines Eingriffs zeigen und erst nach deiner ausdrücklichen Antwort
handeln. „Löschen über den Agenten erlauben“ erlaubt ihm, einen Titel zu löschen, immer mit
Rückfrage und Code.

**Mehrere Personen:** Ohne Einstellung zählt jede Nachricht an Hermes als
deine. Sollen andere ihm auch schreiben, leg unter Einstellungen → Personen zuerst dich selbst
an, mit deinem Namen im Chat (etwa `@alex:matrix.example.org`) und „Über Hermes: Alles, wie ein
Admin“, dann die anderen mit „Suchen und anfragen“ und ihrem Seerr-Konto. Danach unter
Einstellungen → Hermes „Personen unterscheiden“ einschalten und den aktuellen Skill (ab 1.4.0) in
Hermes ablegen. Ihre Anfragen stehen in Seerr unter ihrem Namen, jede sieht nur ihre eigenen, und wer
nicht eingetragen ist, bekommt eine Absage ([personen.md](personen.md#hermes-und-mehrere-personen)).

## Pflege

- **Update:** [CHANGELOG.md](../CHANGELOG.md) lesen, die Version im Compose-Eintrag erhöhen,
  `yams start filmarr`. Vor den Änderungen an der Datenbank legt Filmarr selbst eine Kopie an.
  Wer den [Update-Hinweis](updates.md) eingeschaltet hat, sieht eine neue Version oben in der
  Leiste und auf der Systemseite, mit dem, was neu ist, und der fertigen Zeile für den
  Compose-Eintrag.
- **Sicherung:** täglich von selbst. Unter **System → Sicherungen** lässt sich eine Sicherung
  anlegen und herunterladen. Sie enthält auch den Schlüssel zu den Zugangsdaten, also gut
  aufbewahren. Wiederherstellen geht auf der Kommandozeile und auch auf der
  Systemseite: Sicherung hochladen, vormerken, Filmarr startet neu und spielt sie ein
  ([betrieb.md](betrieb.md#wiederherstellen)).
- **Wenn etwas nicht geht:** zuerst **Eingriffe** und **System** ansehen (gestörte Verbindungen,
  Meldungen der Dienste, wenig Platz). Auf der Systemseite zeigt „Einrichtung prüfen“, was nicht
  zusammenpasst. Unter Einstellungen → Verbindungen „Verbindung testen“.
  Das Protokoll steht auf der Systemseite, sonst `docker logs filmarr`. Kommst du über Keycloak
  nicht hinein, meldest du dich mit dem lokalen Admin aus Schritt 2 an.

## Weiterlesen

- [installation.md](installation.md): alle Schritte im Detail, auch ohne YAMS
- [probebetrieb.md](probebetrieb.md) und [abnahme.md](abnahme.md): was im Probebetrieb zu
  prüfen ist
- [hermes.md](hermes.md), [personen.md](personen.md), [eingriffe.md](eingriffe.md),
  [wiedergaben.md](wiedergaben.md), [aufraeumen.md](aufraeumen.md),
  [qualitaet.md](qualitaet.md), [verkleinern.md](verkleinern.md), [betrieb.md](betrieb.md): die
  einzelnen Bereiche
