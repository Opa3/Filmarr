# Installation

Filmarr ist ein Container mit einem Ordner `/config`. Die Dienste, um die es sich kümmert
(Seerr, Radarr, Sonarr, Prowlarr, SABnzbd, qBittorrent, Bazarr, Jellyfin), laufen schon und
bleiben, wo sie sind: Filmarr braucht nur ihre Adressen und API-Keys, und die werden in der
Oberfläche eingetragen, nie in der Compose-Datei. Filmarr fasst keine Mediendateien an und
braucht keinen Medienordner.

- **Auf YAMS:** [Einrichten auf YAMS](#einrichten-auf-yams), Schritt für Schritt bis zum ersten
  Gespräch mit Hermes.
- **Ohne YAMS:** [Mit der Beispiel-Compose](#mit-der-beispiel-compose).

Aktualisieren, Sicherung und der Weg zurück stehen in [betrieb.md](betrieb.md). Für den ersten
Probebetrieb gibt es eine eigene Seite mit Reihenfolge und Prüfpunkten:
[probebetrieb.md](probebetrieb.md).

## Einrichten auf YAMS

In den Beispielen läuft Filmarr unter `https://requests.example.com` (deine eigene Adresse
dort einsetzen) mit eigenem Client in Keycloak. Hermes erreicht Filmarr dann unter
`https://requests.example.com/mcp`.

### 1. Zugang zum Image und Compose-Eintrag

1. Das Image ist `ghcr.io/opa3/filmarr`. Lehnt GHCR den Abruf ab, zuerst den Zugang einrichten
   ([betrieb.md](betrieb.md#zugang-zum-image)).
2. Den Compose-Eintrag aus [betrieb.md](betrieb.md#compose-eintrag-für-yams) in
   `docker-compose.custom.yaml` ergänzen, mit der Version des Releases.
3. `yams start filmarr`. Kommt „manifest unknown“ oder „not found“, ist das Image des
   Releases noch nicht hochgeladen: Die CI braucht dafür nach dem Veröffentlichen ein paar
   Minuten.
4. Prüfen: `docker logs filmarr` zeigt „Starting Filmarr“, die Migrationen und den
   Einrichtungscode. `docker ps` zeigt den Container nach einer halben Minute als `healthy`.

### 2. Erster Start

1. Einrichtungscode holen: `docker logs filmarr 2>&1 | grep "setup code"`.
2. Filmarr im Heimnetz unter `http://<YAMS>:8586` öffnen, mit dem Code einen lokalen Admin
   anlegen ([anmeldung.md](anmeldung.md#erster-start)). Dieser Zugang bleibt der Notzugang,
   auch wenn später Keycloak die Anmeldung übernimmt.

### 3. Hinter dem Reverse-Proxy: `requests.example.com`

1. Im Reverse-Proxy einen Host `requests.example.com` anlegen, der auf `filmarr:8586` (oder
   `<YAMS>:8586`) zeigt, mit HTTPS. Den ganzen Host durchreichen, ohne vorgeschaltete Anmeldung
   (Basic Auth, Authelia oder Ähnliches): Filmarr meldet selbst an, und Hermes und die Webhooks
   kommen sonst nicht durch.
2. Im Compose-Eintrag `FORWARDED_ALLOW_IPS` auf die Adresse des Proxys setzen, nie auf `*`,
   und `yams start filmarr`. Dann sieht Filmarr `https` und die echte Adresse des Browsers
   ([anmeldung.md](anmeldung.md#hinter-einem-reverse-proxy)).
3. In Filmarr unter Einstellungen → Allgemein die **Adresse von Filmarr**
   `https://requests.example.com` eintragen. Sie steht in jedem Link, den Filmarr nach außen
   gibt (Rückweg von Keycloak, Benachrichtigungen, Rückmeldungen an Hermes).

**Worauf der Proxy achten muss:** Die Live-Aktualisierung (`/api/v1/live`) ist ein
Datenstrom, der offen bleibt (Server-Sent Events). Filmarr schickt dafür
`X-Accel-Buffering: no` und alle 15 Sekunden ein Lebenszeichen; ein Proxy darf die Antwort
nicht puffern und die Verbindung nicht nach 60 Sekunden schließen. Webhooks (`/api/hooks/…`)
und Hermes (`/mcp`) weisen sich mit dem Kopf `Authorization` aus; der Proxy muss ihn
unverändert weitergeben. Nginx Proxy Manager und Traefik tun beides in der Grundeinstellung.

### 4. Anmeldung über Keycloak

In Keycloak einen **eigenen Client** `filmarr` anlegen, wie es
[anmeldung.md](anmeldung.md#keycloak-einrichten) beschreibt. Die Werte für
`requests.example.com`:

| Feld in Keycloak | Wert |
| --- | --- |
| Client ID | `filmarr` |
| Client authentication | an (das Secret steht danach unter *Credentials*) |
| Authentication flow | nur „Standard flow“ |
| Valid redirect URIs | `https://requests.example.com/api/v1/auth/oidc/callback` |
| Valid post logout redirect URIs | `https://requests.example.com/login` |
| Mapper (Client scopes → filmarr-dedicated) | wie bei AudioARR: „User Realm Role“, Token Claim Name `groups`, Multivalued an, „Add to ID token“ an |

In Filmarr unter Einstellungen → Anmeldung: Aussteller `https://<keycloak>/realms/<realm>`,
Client-ID `filmarr`, Client-Secret, speichern, „Verbindung testen“. Dann unter „Wer darf herein?“
eine Zeile der Art **Gruppe** mit dem Namen der Realm-Rolle, die Admin sein soll, anlegen
(ohne Zeile kommt über Keycloak niemand herein), „Anmeldung über Keycloak einschalten“,
speichern. Die Redirect-URI, die die Seite anzeigt, muss genau der in Keycloak entsprechen.

### 5. Die Dienste verbinden

Einstellungen → Verbindungen, je Dienst „Einrichten“: Adresse, API-Key, „Verbindung testen“,
speichern ([verbindungen.md](verbindungen.md)). Im Netz von YAMS erreicht Filmarr die Dienste
über den Namen ihres Dienstes in der Compose-Datei. Läuft ein Dienst im Netz von gluetun,
gilt die Adresse, die Radarr und Sonarr für ihn eingetragen haben. Die **Adresse für Links**
ist die, unter der ein Mensch den Dienst im Browser öffnet; leer nimmt Filmarr die Adresse.

| Dienst | Adresse (Beispiel) | Wo der API-Key steht | Webhook | Im Dienst umstellen |
| --- | --- | --- | --- | --- |
| Radarr | `http://radarr:7878` | Settings → General → Security → API Key | Knopf „In Radarr eintragen“ | nichts |
| Sonarr | `http://sonarr:8989` | Settings → General → Security → API Key | Knopf „In Sonarr eintragen“ | nichts |
| Seerr | `http://seerr:5055`, Link-Adresse `https://seerr.example.com` | Einstellungen → Allgemein → API-Schlüssel | Knopf „In Seerr eintragen“ | CSRF-Schutz aus (Einstellungen → Netzwerk) |
| Jellyfin | `http://jellyfin:8096`, Link-Adresse wie im Browser | Dashboard → Erweitert → API-Schlüssel, neuen Schlüssel „Filmarr“ anlegen | optional, von Hand mit dem Plugin „Webhook“ | nichts |
| SABnzbd | `http://sabnzbd:8080` | Config → General → Security → API Key (nicht der NZB Key) | – | nichts; Kategorien in Filmarr leer lassen |
| qBittorrent | wie in Radarr unter Settings → Download Clients | Benutzer und Passwort der WebUI, wie in Radarr eingetragen; ab qBittorrent 5.2 geht auch ein API-Key | – | nichts; Kategorien in Filmarr leer lassen |
| Prowlarr | wie in den Indexern von Radarr, ohne die Nummer am Ende | Settings → General → Security → API Key | – | nichts |
| Bazarr | `http://bazarr:6767` | Settings → General → Security → API Key | – | nichts |
| Tdarr (nur zum [Verkleinern](verkleinern.md)) | `http://tdarr:8266` | Tools → API Keys | – | „Auto accept successful transcodes“ aus lassen |

- **Kategorien** (SABnzbd, qBittorrent): Leer heißt, Filmarr nimmt die Kategorien, die Radarr
  und Sonarr bei sich für den Client eingetragen haben, und lässt alle anderen Downloads (etwa
  die von AudioARR) in Ruhe.
- **Webhooks** machen Filmarr nur schneller, ohne sie findet der Abgleich dasselbe später. Im
  Feld „Adresse von Filmarr für Radarr“ (ebenso Sonarr, Seerr) `http://filmarr:8586` eintragen,
  dann „In Radarr eintragen“: So bleibt der Weg im Netz von YAMS und hängt nicht am Proxy. Radarr und Sonarr rufen die Adresse beim Eintragen
  einmal auf und lehnen ab, wenn Filmarr dort nicht antwortet. Seerr hat nur einen Webhook;
  zeigt er schon woandershin, fragt Filmarr, ob er ersetzt werden soll.
- **Jellyfin-Plugin** (optional): Plugin „Webhook“ aus dem Katalog, Ziel „Generic
  Destination“ mit der Adresse und dem Kopf `Authorization`, die die Karte von Jellyfin zum
  Kopieren zeigt, Ereignisse „Item Added“, „Playback Start“, „Playback Stop“, „Send All
  Properties“ an ([jellyfin.md](jellyfin.md#ereignisse-über-das-webhook-plugin)).

Nach dem Speichern prüft Filmarr jede Verbindung alle zwei Minuten. Der erste Abgleich liest
alles ein, das dauert je nach Bibliothek ein paar Minuten; Filme & Serien füllt sich dabei.

### 6. Hermes

Alles Nötige steht in [hermes.md](hermes.md#einrichten): in Seerr CSRF-Schutz aus und ein Konto
für Hermes, in Filmarr unter Einstellungen → Hermes die Werkzeuge einschalten, das Seerr-Konto
wählen und ein Token erzeugen, in `~/.hermes/config.yaml` den Server
`https://requests.example.com/mcp` mit dem Token eintragen, den Skill nach
`~/.hermes/skills/media/filmarr/SKILL.md` legen (hängt auch AudioARR an Hermes, dazu der Skill
`medien` nach `~/.hermes/skills/media/medien/SKILL.md`, siehe
[hermes.md](hermes.md#gemeinsamer-skill-für-filme-serien-und-hörbücher)) und in Matrix `/reset`
schicken. Für die
Rückmeldungen die Route `filmarr` in Hermes eintragen, die Adresse des Webhooks von Hermes in
Filmarr eintragen, einschalten und „Rückmeldung testen“
([hermes.md](hermes.md#rückmeldungen-route-in-hermes-adresse-in-filmarr)).

### 7. Benachrichtigungen (wahlweise)

Einstellungen → Benachrichtigungen: Kanäle (Web-Push, E-Mail, ntfy, Matrix, Webhook) und welche
Ereignisse wohin gehen ([benachrichtigungen.md](benachrichtigungen.md)). Für Web-Push auf dem
iPhone Filmarr zuerst zum Home-Bildschirm hinzufügen.

## Mit der Beispiel-Compose

[`docker/compose.example.yaml`](../docker/compose.example.yaml) startet Filmarr allein.

1. Einen Ordner anlegen, etwa `/opt/filmarr`, und hineinkopieren:
   `docker/compose.example.yaml` als `compose.yaml`, `docker/env.example` als `.env`.
2. `.env` anpassen:
   - `PUID`, `PGID`, `TZ`: Benutzer und Gruppe, denen der Konfigurationsordner gehört, Zeitzone.
   - `CONFIG_ROOT`: darunter legt Filmarr den Ordner `filmarr` an.
   - `FILMARR_VERSION`: leer lassen für die Version aus der Compose-Datei.
3. Das Image ist `ghcr.io/opa3/filmarr`. Lehnt GHCR den Abruf ab, zuerst den Zugang einrichten
   ([betrieb.md](betrieb.md#zugang-zum-image)).
4. `docker compose up -d`.
5. Den Einrichtungscode aus dem Log holen (`docker compose logs filmarr | grep "setup code"`),
   `http://<host>:8586` öffnen und damit den Admin-Zugang anlegen
   ([anmeldung.md](anmeldung.md#erster-start)).
6. Hinter einem Reverse-Proxy: `FORWARDED_ALLOW_IPS` in der Compose-Datei setzen
   ([anmeldung.md](anmeldung.md#hinter-einem-reverse-proxy)) und die Hinweise zum Proxy oben
   beachten.
7. Weiter wie auf YAMS ab [Schritt 4](#4-anmeldung-über-keycloak).

**Update:** `FILMARR_VERSION` in der `.env` setzen oder die Version in `compose.yaml` erhöhen,
dann `docker compose pull && docker compose up -d`. Vorher [CHANGELOG.md](../CHANGELOG.md)
lesen. Mit `FILMARR_VERSION=latest` bleibt die Nummer weg, und `pull` holt immer das neueste
Release ([betrieb.md](betrieb.md#latest-statt-fester-version)).

**Prüfen:** `docker compose config` zeigt die fertige Konfiguration mit allen Werten aus der
`.env`. Die CI prüft die Beispiel-Compose bei jedem Lauf auf diese Weise.

## Rechte des Containers

Filmarr startet als root, gibt `/config` an `PUID:PGID` und läuft danach dauerhaft als dieser
Nutzer. Mehr kann der Container in der Beispiel-Compose auch nicht: Alle übrigen Rechte von root
sind weg (`cap_drop`), kein Programm darin bekommt welche dazu (`no-new-privileges`), und sein
Dateisystem ist bis auf `/config` und `/tmp` schreibgeschützt. Steht Filmarr nur hinter einem
Reverse-Proxy im selben Docker-Netz, kann der Eintrag `ports` weg: Dann führt kein Weg am Proxy
vorbei.

## Was wohin gehört

- **Compose-Datei und `.env`:** nur, was der Container vor dem Start braucht: Benutzer, Pfad,
  Zeitzone, Version, Adresse des Proxys.
- **Oberfläche von Filmarr:** alle Adressen, Logins und API-Keys der Dienste, Keycloak, Hermes.
  Sie stehen nie in der Compose-Datei, sondern verschlüsselt in `/config`.

## Ausprobieren ohne echte Dienste

`FILMARR_DEMO=1` mit einem eigenen, leeren Konfigurationsordner startet Filmarr gegen eine
nachgebaute Welt aller acht Dienste ([abgleich.md](abgleich.md#die-demo-welt)). Darin lässt sich
auch Hermes anschließen: Die Demo-Seerr findet ein paar Titel, die noch niemand angefragt hat,
und jeder geht nach der Anfrage seinen eigenen Weg. Nie mit dem echten `/config` starten: Die
Demo legt Verbindungen an.
