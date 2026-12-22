# Probebetrieb auf YAMS

Der erste Lauf von Filmarr gegen die echten Dienste (FP-24.3, Issue #104). Bis hierher lief
alles nur gegen nachgebaute Dienste: die Testdaten der Adapter und die Demo-Welt
([abgleich.md](abgleich.md#die-demo-welt)), durch die der durchgehende Test eine Anfrage von
Hermes bis Jellyfin schickt. Diese Seite sagt, in welcher Reihenfolge Filmarr auf YAMS in Betrieb
geht, und sammelt alle Punkte, die sich erst an den echten Diensten zeigen.

- Die Schritte im Einzelnen stehen in [installation.md](installation.md#einrichten-auf-yams),
  hier nur die Reihenfolge und was nach jedem Schritt zu sehen ist.
- Abgehakt wird mit der Checkliste [abnahme.md](abnahme.md) (M0 bis M3).
- Was auffällt: als Issue mit Version und Datum, ohne Zugangsdaten, Tokens oder interne
  Adressen.
- Punkte mit *(Protokoll)* sieht man nicht in der Oberfläche. Sie stehen im Protokoll:
  Systemseite → Protokoll, oder `docker logs filmarr > filmarr.log`. Geheimnisse sind darin
  maskiert; die Datei gehört trotzdem nicht ungeprüft in ein Issue.

## Reihenfolge für den ersten Start

| # | Schritt | Was du danach siehst |
| --- | --- | --- |
| 1 | Release mit der gewünschten Version wählen oder anlegen ([betrieb.md](betrieb.md#image-und-versionen)) | Der Lauf des Tags ist grün, `docker pull ghcr.io/opa3/filmarr:<version>` auf YAMS klappt |
| 2 | Compose-Eintrag in `docker-compose.custom.yaml`, `yams start filmarr` | `docker ps`: `filmarr` ist nach einer halben Minute `healthy`; im Log „Starting Filmarr“ und der Einrichtungscode |
| 3 | `http://<YAMS>:8586` öffnen, mit dem Code den lokalen Admin anlegen | Die Übersicht mit dem Hinweis, dass noch keine Dienste verbunden sind |
| 4 | Reverse-Proxy für `requests.example.com`, `FORWARDED_ALLOW_IPS`, `yams start filmarr`, Einstellungen → Allgemein: Adresse von Filmarr | `https://requests.example.com` zeigt die Anmeldeseite; Einstellungen → Anmeldung zeigt die Redirect-URI mit `https://requests.example.com` |
| 5 | Client `filmarr` in Keycloak, Einstellungen → Anmeldung, Zeile unter „Wer darf herein?“, einschalten | „Mit Keycloak anmelden“ bringt dich herein; ein Konto ohne Admin-Rolle landet auf „Kein Zugriff“ |
| 6 | In Seerr den CSRF-Schutz ausschalten | – (ohne das scheitern Freigeben, Ablehnen und jede Anfrage von Hermes) |
| 7 | Verbindungen: Radarr, Sonarr, Seerr, Jellyfin, dann SABnzbd, qBittorrent, Prowlarr, Bazarr | Jede Karte „Verbunden“ mit der Version, die der Dienst selbst zeigt; die Zeile oben auf der Übersicht ebenso |
| 8 | Webhooks: „In Radarr eintragen“, „In Sonarr eintragen“, „In Seerr eintragen“ mit `http://filmarr:8586`; wahlweise das Plugin in Jellyfin | In Radarr und Sonarr unter Settings → Connect ein Eintrag „Filmarr“; nach der nächsten Aktion im Dienst „Zuletzt empfangen“ auf der Karte |
| 9 | Den ersten Abgleich abwarten (je nach Bibliothek einige Minuten) | Filme & Serien füllt sich; die Übersicht zeigt keinen Fehler im Abgleich; Anfragen zeigt die Anfragen aus Seerr |
| 10 | Hermes: Seerr-Konto wählen, Werkzeuge einschalten, Token, `config.yaml`, Skill, `/reset` ([hermes.md](hermes.md#einrichten)) | Auf „Läuft bei Filmarr alles?“ antwortet Hermes mit dem Stand der Dienste |
| 11 | Rückmeldungen: Secret erzeugen, Route `filmarr` in Hermes, Webhook des Agenten in Filmarr, einschalten, „Rückmeldung testen“ | Die Testnachricht steht im Matrix-Raum von Hermes |
| 12 | Die erste echte Anfrage im Chat, am besten ein kleiner Film | Siehe unten |
| 13 | Wahlweise Benachrichtigungen: Kanäle, „Verbindung testen“, Regeln | Je Kanal eine Testnachricht |
| 14 | [abnahme.md](abnahme.md) M0 bis M3 durchgehen, Ergebnis an #104 | – |

**Die erste Anfrage (Schritt 12)** zeigt den ganzen Weg auf einmal: „Hol mir <Film>“ im Chat.
Hermes sucht, fragt nach und fragt dann an. In Seerr steht die Anfrage unter dem Konto von
Hermes und ist sofort freigegeben; in Filmarr unter Anfragen, und die Seite des Titels zeigt die
Spur: freigegeben, gesucht, lädt, wird importiert, importiert, in Jellyfin. Ohne Webhooks springt
„freigegeben“ erst beim Laden oder nach bis zu 30 Minuten weiter. Ist der Film in Jellyfin,
schreibt Hermes von selbst, mit Link. Kommt nichts, hilft „Wie weit ist <Film>?“ im Chat und
die Seite des Titels in Filmarr.

## Was sich erst an den echten Diensten zeigt

Gesammelt aus den Abschnitten „Für den Probebetrieb offen“ aller Dokus, nach Dienst. Die
Abschnitte dort bleiben die Quelle; was hier erledigt ist, wird dort mit gestrichen.

### Filmarr selbst auf YAMS

- **Image:** Reicht die Anmeldung bei GHCR von AudioARR? Der erste `pull` klappt
  ([betrieb.md](betrieb.md)).
- **Start mit `PUID`/`PGID`** der anderen Dienste: `/config/filmarr` gehört danach diesem
  Benutzer, `docker top filmarr` zeigt ihn beim Prozess.
- **Neustart aus der Oberfläche** (Systemseite → „Jetzt neu starten“): Filmarr ist nach
  wenigen Sekunden wieder da, die Anmeldung bleibt ([betrieb.md](betrieb.md),
  [oberflaeche.md](oberflaeche.md)).
- **Tägliche Sicherung:** Am Tag nach dem Start liegt eine `…-daily.tar` in
  `/config/backups`, sie gehört `PUID:PGID`; nach einer Woche sind es höchstens sieben
  ([jobs.md](jobs.md)).
- **Wiederherstellen** einmal mit einer echten Sicherung auf der Systemseite (hochladen,
  wiederherstellen, Neustart) und einmal auf der Kommandozeile: Filmarr startet danach mit dem
  Stand der Sicherung, die Karte nennt den gesicherten Stand davor
  ([betrieb.md](betrieb.md#wiederherstellen)).
- **`docker stop` mit laufenden Jobs:** Nach dem Start laufen sie neu, nichts bleibt als
  „läuft“ stehen *(Protokoll)* ([jobs.md](jobs.md)).
- **Am Handy, hell und dunkel:** Die Seiten sind lesbar, nichts läuft über den Rand
  ([oberflaeche.md](oberflaeche.md)).
- **Als App auf dem iPhone:** Symbol, Name und Farben auf dem Home-Bildschirm sehen aus wie
  gedacht ([benachrichtigungen.md](benachrichtigungen.md), [ueberblick.md](ueberblick.md)).

### Reverse-Proxy und Keycloak

- **Redirect-URI:** Einstellungen → Anmeldung zeigt `https://requests.example.com/…`, auch
  bevor die Adresse von Filmarr eingetragen ist, sobald `FORWARDED_ALLOW_IPS` stimmt
  ([einstellungen.md](einstellungen.md), [anmeldung.md](anmeldung.md)).
- **Anmeldung über Keycloak** mit einem Admin-Konto und einem ohne Zuordnung („Kein Zugriff“).
- **Zuordnung:** Die Zeile der Art „Gruppe“ mit dem Namen der Realm-Rolle passt (wie bei
  AudioARR, Mapper „User Realm Role“ in `groups`).
- **Abmelden bei Keycloak** mit „Beim Abmelden auch bei Keycloak abmelden“: Danach fragt
  Keycloak beim nächsten Anmelden wieder nach dem Passwort.
- **Cookies hinter dem Proxy:** Die Cookies von Filmarr tragen `Secure` (Entwicklerwerkzeuge
  des Browsers → Cookies); falsche Passwörter zählen je Adresse des Browsers, nicht alle
  zusammen unter der Adresse des Proxys *(Protokoll)*.
- **Live-Aktualisierung durch den Proxy:** Der Fortschritt eines Downloads auf Aktivität läuft
  ohne Neuladen weiter, auch nach ein paar Minuten ([ueberblick.md](ueberblick.md)).
- **Webhooks und `/mcp` durch den Proxy:** Kommen die Kopfzeile `Authorization` und der Aufruf
  an? Nur wichtig, wenn ein Dienst Filmarr über `requests.example.com` statt über
  `http://filmarr:8586` erreicht ([verbindungen.md](verbindungen.md), [hermes.md](hermes.md)).

### Radarr und Sonarr

- **Verbindung:** „Verbunden“ mit der Version, die Radarr und Sonarr unter System → Status
  zeigen; ein gestoppter Dienst wird „Nicht erreichbar“ ([verbindungen.md](verbindungen.md)).
- **Wege zum API-Key** in den Texten des Dialogs stimmen mit den Oberflächen auf `latest`
  überein.
- **„In Radarr / Sonarr eintragen“** klappt; Radarr und Sonarr erreichen
  `http://filmarr:8586` aus ihrem Netz, auch wenn sie hinter gluetun laufen
  ([radarr-sonarr.md](radarr-sonarr.md)).
- **Webhooks kommen an,** auch das Test-Ereignis beim Speichern (Passwort per HTTP Basic); wie
  viele bei einem Staffelpaket kommen *(Protokoll)* ([abgleich.md](abgleich.md)).
- **Antworten der echten Versionen** passen zu den Testdaten (Queue, Verlauf, manueller Import,
  `ManualInteractionRequired`, bei Sonarr Datei gegen ganzen Download) *(Protokoll)*.
- **Kennung des Downloads im Verlauf** bei Import und Fehler: Kein Ereignis steht zweimal auf
  der Seite eines Titels ([abgleich.md](abgleich.md)).
- **Meldungen der Queue** (etwa warum ein Import wartet) sagen auf der Seite eines Titels
  genug, oder es braucht eigene Erklärungen.
- **Größe der Queue im Alltag** (200 je Seite) und ob 120 Sekunden für die interaktive Suche
  reichen *(Protokoll)*.
- **Titel anlegen, manueller Import, Grab eines abgelehnten Treffers:** kommen mit den
  Eingriffen (FP-14) zum ersten Mal vor; im Probebetrieb von M3 noch nicht zu prüfen.
- **Ohne Webhooks** steht ein neu angefragter Titel bis zum Laden oder bis zu 30 Minuten auf
  „Freigegeben“ statt „Gesucht“; mit Webhooks sofort ([abgleich.md](abgleich.md)).
- **Links** von der Seite eines Titels öffnen den Film oder die Serie in Radarr und Sonarr
  ([ueberblick.md](ueberblick.md)).

### Seerr

- **Verbindung** mit Version und Name ([seerr.md](seerr.md)); der CSRF-Schutz ist aus.
- **„In Seerr eintragen“:** Danach in Seerr beim Webhook auf „Test“ drücken; die Karte zeigt
  „Zuletzt empfangen“, das Protokoll keinen Fehler *(Protokoll)*.
- **Anfragen und Zähler:** Anfragen in Filmarr zeigt dieselben Anfragen wie Seerr, mit Person,
  4K und Staffeln; wie lange Liste und Zähler beim eigenen Bestand brauchen.
- **Freigeben und Ablehnen** aus Filmarr wirken in Seerr ([ueberblick.md](ueberblick.md)).
- **Das Konto für Hermes:** Anfragen sind sofort freigegeben; ob ein Kontingent zählt.
- **Anfragen im Namen einer Person** (`X-API-User`) und deren automatische Freigabe: kommt erst
  mit mehreren Personen (FP-22) vor.
- **`updatedAt` bei jeder Änderung:** Eine Änderung einer Anfrage in Seerr (etwa dort
  freigegeben) ist nach etwa einer Minute in Filmarr, nicht erst nach einer Stunde
  ([abgleich.md](abgleich.md)).
- **Suche auf Deutsch:** Hermes findet deutsche Titel mit Postern.
- **Links** auf `https://seerr.example.com` öffnen die richtige Seite.

### Jellyfin

- **Version und API-Key:** Welche Version läuft („ab 10.9“ ist ungeprüft); der Schlüssel aus dem
  Dashboard sieht alle Bibliotheken, auch versteckte, und die Konten aus LDAP
  ([jellyfin.md](jellyfin.md)).
- **Kennungen:** Welche Kennungen die Einträge tragen (TMDB, TVDB nur mit Plugin). Eine Serie,
  die Sonarr nur mit TVDB kennt, führt Filmarr sonst erst zusammen, wenn Seerr oder Jellyfin
  beide Kennungen nennt. Bis dahin zeigt die Seite einer solchen Serie keine Folgen in
  Jellyfin, obwohl es welche gibt *(Protokoll)* ([datenmodell.md](datenmodell.md)).
- **Bestand:** Keine „fehlenden Folgen“ aus dem TMDB-Plugin in den Zahlen; die Zahl der Folgen
  in Jellyfin auf der Seite einer Serie stimmt mit Jellyfin.
- **Dauer** des Lesens der ganzen Bibliothek (Last auf Jellyfin beim langsamen Abgleich)
  *(Protokoll)*.
- **„Hinzugefügt am“** in Jellyfin (Scan oder Dateidatum): „Zuletzt angekommen“ auf der Übersicht
  zeigt die Titel in der Reihenfolge, in der sie wirklich kamen.
- **Folgen, die beim Scan kurz fehlen** (etwa ein Laufwerk fehlt): Dann meldet Filmarr sie beim
  Wiederauftauchen ein zweites Mal als neu, auch an Hermes ([abgleich.md](abgleich.md)).
- **Suche** nach deutschen Titeln, Originaltiteln und Titeln mit Satzzeichen trifft.
- **Links** öffnen den Titel, auch von außen über die öffentliche Adresse.
- **Wiedergaben, Gesehen-Stand, Scan:** werden erst mit FP-17 und FP-25 sichtbar; bis dahin
  *(Protokoll)*.
- **Webhook-Plugin** (wahlweise): Die Kopfzeile der „Generic Destination“ kommt an; Namen und
  Formen der Werte, wie schnell „Item Added“ nach einem Import kommt und wie viele Nachrichten
  eine Staffel auslöst *(Protokoll)*.

### SABnzbd und qBittorrent

- **Verbindung** mit Version; qBittorrent mit Benutzer und Passwort, ab 5.2 wahlweise mit
  API-Key ([download-clients.md](download-clients.md)).
- **Kategorien:** Aktivität zeigt alle Downloads von Radarr und Sonarr und keinen von
  AudioARR; sonst die Kategorien in der Verbindung eintragen ([abgleich.md](abgleich.md)).
- **Antworten der echten Versionen** passen zu den Testdaten (Queue und Verlauf von SABnzbd,
  `torrents/info` von qBittorrent) *(Protokoll)*.
- **Freier Platz** steht in der Antwort von qBittorrent (`free_space_on_disk`); zu sehen erst
  mit der Systemseite (FP-18.1) *(Protokoll)*.
- **Fertige Torrents** stehen als fertig da, nicht als angehalten (`stoppedUP`).
- **Sperre nach falschen Anmeldungen** bei qBittorrent: Nach einem falschen Passwort sperrt
  qBittorrent Filmarr nicht aus *(Protokoll)*.
- **SABnzbd im Detail** (`nzo_ids` im Verlauf, `retry`, Pause mit Zeit, 100 Einträge Verlauf je
  Kategorie): kommt mit den Eingriffen (FP-14) zum Tragen *(Protokoll)*.

### Prowlarr

- **Verbindung** mit Version ([prowlarr.md](prowlarr.md)).
- **Antworten** zu Indexern, Stand und Statistik passen zu den Testdaten *(Protokoll)*.
- **Test eines Indexers** mit den maskierten Feldern, Log in der Datenbank, abgemeldete
  Anwendungen auch mit deutscher Oberfläche, Zeitlimits 120 und 600 Sekunden: kommt mit den
  Eingriffen (FP-14) und der Systemseite (FP-18) zum Tragen *(Protokoll)*.

### Bazarr

- **Version** (geprüft ist 1.6.2) und Verbindung ([bazarr.md](bazarr.md)).
- **Fehlende Untertitel** auf der Seite eines Titels stimmen mit Bazarr; die Spur zeigt den
  Schritt „Untertitel“.
- **Wie oft Bazarr nachlädt** und ob der Abgleich alle 15 Minuten reicht ([abgleich.md](abgleich.md)).
- **Zeiten im Verlauf:** keine Meldung „unexpected time in the history“ *(Protokoll)*.
- **Seite „Untertitel“:** fehlende Sprachen je Film, Serie und Folge, gesperrte Anbieter mit
  „bis etwa“, Warteschlange, Suchen je Staffel, Folge und Sprache, manuelle Suche und Laden,
  Sperren aufheben, Links nach Bazarr ([untertitel.md](untertitel.md#für-den-probebetrieb-offen)).
- **Health-Meldungen, Live-Verbindung zu Radarr und Sonarr, eingebettete Spuren,
  Pfadzuordnung:** *(Protokoll)*.

### Hermes

- **Werkzeuge:** Hermes findet sie nach `/reload-mcp` und `/reset`, nimmt für Filme Filmarr und
  für Hörbücher AudioARR und entscheidet bei einem Titel ohne Angabe mit dem Skill `medien`:
  Passt nur ein Treffer, nimmt er ihn; ist der Titel in einer App schon da, sagt er das und
  bietet die andere an; nach der Art fragt er nur, wenn beide passen und beide noch angefragt
  werden können ([hermes.md](hermes.md#gemeinsamer-skill-für-filme-serien-und-hörbücher)).
- **Erste Anfrage:** wie oben in Schritt 12.
- **Rückmeldungen:** Filmarr erreicht Hermes unter `http://<hermes>:8644` (gemeinsames Netz); die
  Testnachricht kommt an; eine echte Ankunft kommt einmal, mit Link.
- **Antwort auf eine Rückmeldung** („wann kommt der Rest?“): Hermes weiß, welcher Titel gemeint
  ist (`mirror_to_session`).
- **Wie oft Hermes meldet:** bei Serien, die Folge für Folge ankommen, nicht zu oft und nicht zu
  selten; die Sätze sind gut lesbar.

### Benachrichtigungen

Je Kanal „Verbindung testen“, dann ein echtes Ereignis über die Regeln
([benachrichtigungen.md](benachrichtigungen.md)):

- **E-Mail:** Port und Verschlüsselung (587 mit `starttls` oder 465 mit `tls`),
  Absender passend zum Konto; die Mail landet nicht im Spam.
- **Matrix:** eigenes Konto für Filmarr im Raum; ein Alias wird aufgelöst. In einem
  verschlüsselten Raum markiert Element die Nachrichten als unverschlüsselt.
- **ntfy:** eigener Server oder `ntfy.sh`, Token, Priorität und Emoji in der App.
- **Web-Push:** am Rechner (Chrome, Firefox), unter Android, auf dem iPhone nur in der
  installierten App (iOS 16.4 oder neuer); ob eine dringende Nachricht ein schlafendes Handy
  weckt.
- **Discord:** lange Texte und Links sehen aus wie gedacht.

### Aufräumen

- Ob die Vorgaben bei der eigenen Bibliothek sinnvoll viel vorschlagen; eine Staffel und einen Film
  von der Seite „Aufräumen“ löschen und danach Sonarr, Radarr, Jellyfin und Seerr ansehen
  ([aufraeumen.md](aufraeumen.md#für-den-probebetrieb-offen)).

### Qualitätsregeln

Aus nach der Installation; zum Prüfen unter Einstellungen → Qualität einschalten
([qualitaet.md](qualitaet.md#für-den-probebetrieb-offen)):

- **Abgleich:** „Jetzt abgleichen“ legt das Profil „Filmarr“ mit den Formaten `Filmarr: …` in
  Radarr und Sonarr an und das Sprachprofil „Filmarr“ in Bazarr; ein zweiter Abgleich meldet
  „Unverändert“.
- **Seerr:** Standardprofil „Filmarr“ bei den Servern wählen, danach hört die Warnung auf.
- **„Auf Titel anwenden“:** erst die Zahlen in der Nachfrage ansehen, dann umstellen und in
  Radarr, Sonarr und Bazarr nachsehen, ob die Titel auf „Filmarr“ stehen; Dateien und
  Überwachung bleiben, wie sie waren.
- **Eine neue Anfrage** (auch über Hermes) kommt mit dem Profil „Filmarr“ an, und Radarr oder
  Sonarr wählt danach eine Fassung nach den Regeln: Sprachreihenfolge (sie geht vor der
  Auflösung: deutsch in 720p vor englisch in 1080p), Größenlimit, nichts über der größten
  Auflösung; eine vorhandene 4K-Datei bleibt liegen. Dazu je eine Fassung mit „German DL“, mit „MULTi“ allein und ohne
  Sprachangabe im Namen (Radarr und Sonarr lesen „MULTi“ allein als „Unbekannt“).

### Abgleich und Überblick über alle Dienste

- **Abstände** der drei Takte passen zur eigenen Bibliothek; der langsame Abgleich ist durch,
  bevor der nächste fällig ist *(Protokoll)* ([abgleich.md](abgleich.md)).
- **Poster:** Filmarr erreicht `image.tmdb.org` von YAMS aus (sonst nur Platzhalter); wie groß
  `/config/posters` wird und wie die Kacheln mit echten Postern wirken.
- **Folgen einer großen Serie:** Ein Klick auf eine Staffel lädt ihre Folgen schnell genug.
- **Liste Filme & Serien:** lädt schnell genug; 48 je Seite passen.
- **Zahlen der Übersicht:** zeigen das, was man beim Öffnen wissen will.
- **Felder der echten Versionen** (`released_at`, Stand der Überwachung, Staffeln einer
  Anfrage) kommen so an, wie die Adapter es annehmen *(Protokoll)*
  ([datenmodell.md](datenmodell.md)).
- **Größe der Datenbank** bei der eigenen Bibliothek und wie lange der langsame Abgleich dafür
  braucht (Systemseite, Jobs).
