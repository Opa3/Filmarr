# Einführung

Beim ersten Start führt Filmarr durch das Verbinden der Dienste: der **Einrichtungs-Assistent**
unter `/setup`. Sind Dienste verbunden, zeigt ein **Rundgang** einmal die Seiten. Alles gibt es
auf Deutsch und Englisch.

Code: `frontend/src/routes/setup/+page.svelte` (die Seite), `frontend/src/lib/setup/` (Schritte in
`steps.ts`, die Teile für Hermes, den Skill, Jellyfin und die Zusammenfassung), Texte in
`lib/i18n/messages/setup.{de,en}.ts`; der Rundgang in `frontend/src/lib/tour/`, Texte in
`lib/i18n/messages/tour.{de,en}.ts`. Was die Person gesehen hat, liegt an ihrem Konto
(`lib/account/account.svelte.ts`, [Am Konto gemerkt](#am-konto-gemerkt)).

## Einrichtungs-Assistent

### Wann er erscheint

- **Von selbst:** auf der Übersicht (`/`), solange es keine einzige Verbindung gibt und die Person
  ihn nicht beiseitegelegt hat. Die Übersicht leitet dann nach `/setup` weiter. Auf jeder anderen
  Seite nicht: Wer über einen Link kommt, soll sehen, weswegen er gekommen ist.
- **Von Hand, jederzeit:** Einstellungen → Verbindungen, „Einrichtungs-Assistent öffnen“, und
  auf der leeren Übersicht der Knopf daneben.
- **Beiseitegelegt** ist er mit „Assistent schließen“ (oben rechts) oder „Zur Übersicht“ am Ende.
  Danach öffnet er sich nicht mehr von selbst, auch nicht in einem anderen Browser. Wer ihn mit
  dem Schließen des Tabs verlässt, bekommt ihn beim nächsten Mal wieder, solange nichts
  verbunden ist.

### Die Schritte

| Schritt | Inhalt |
| --- | --- |
| Willkommen | was man braucht (Adresse und API-Key je Dienst, Zugriff auf Hermes), was Filmarr in den Diensten ändert |
| Seerr, Radarr, Sonarr, Jellyfin | je ein Dienst |
| Download-Clients | SABnzbd und qBittorrent |
| Prowlarr, Bazarr | je ein Dienst |
| Hermes: Zugang | Werkzeuge an, Sprache, Seerr-Konto, Token und Eintrag für `config.yaml` |
| Hermes: Skill | `SKILL.md` zum Herunterladen, wohin sie gehört, `/reset` |
| Hermes: Rückmeldungen | Adresse der Route, Secret, Eintrag für `config.yaml`, Test |
| Fertig | Stand jedes Dienstes und von Hermes, je mit „Ändern“ zum Schritt |

Der Schritt steht in der Adresse (`/setup?step=radarr`): „Zurück“ des Browsers und Neuladen
behalten ihn. Breit steht links die Liste der Schritte; ein Dienst mit Verbindung hat einen
Haken, der Schritt der Download-Clients einen Punkt, solange nur einer der beiden verbunden ist.
Am Handy steht stattdessen „Schritt 4 von 12 · Sonarr“ mit einem Balken.

Unten „Zurück“ und „Weiter“. Ist im Schritt noch kein Dienst verbunden, heißt „Weiter“
„Überspringen“ und ist kein Hauptknopf. Jeder Schritt lässt sich überspringen.

### Ein Dienst

Der Assistent baut nichts nach, er nimmt die Teile der Seite „Verbindungen“
([verbindungen.md](verbindungen.md#die-seite)):

- **Ohne Verbindung:** das Formular des Dialogs, hier direkt in der Seite
  (`lib/connections/ConnectionForm.svelte`, der Dialog `ConnectionDialog` ist nur noch der Rahmen
  darum): Adresse, API-Key mit dem Satz, wo er steht, bei qBittorrent Benutzer und Passwort, bei
  SABnzbd und qBittorrent die Kategorien, Name, Adresse für Links. „Verbindung testen“ und
  „Anlegen“.
- **Mit Verbindung:** die Karte der Verbindung (Stand, Version, Bearbeiten, Jetzt prüfen,
  Abschalten). Bei Seerr, Radarr, Sonarr und Jellyfin ist der Webhook gleich aufgeklappt:
  Adresse von Filmarr, Webhook-Adresse und Geheimnis zum Kopieren, bei Seerr, Radarr und Sonarr
  „In … eintragen“. Die Adresse von Filmarr tippt man einmal; der Assistent nimmt sie für die
  folgenden Dienste mit.
- **Jellyfin:** darunter die Anleitung für das Webhook-Plugin
  ([jellyfin.md](jellyfin.md#ereignisse-über-das-webhook-plugin)), als wahlweise gekennzeichnet:
  Filmarr geht auch ohne.

Eine neue Verbindung steht zuerst auf „Wird geprüft“; der Assistent fragt dann alle 3 Sekunden
nach, bis die erste Prüfung da ist, sonst alle 30 Sekunden (wie die Seite „Verbindungen“).

### Was er in den Diensten ändert

Nichts ohne einen Knopf, der es sagt. „Verbindung testen“ und „Anlegen“ fragen den Dienst nur.
„In Radarr eintragen“ (ebenso Sonarr, Seerr) legt Filmarrs Webhook im Dienst an und steht als
`action.webhook_installed` im Verlauf ([verbindungen.md](verbindungen.md#webhooks)). Seerrs
einzigen Webhook ersetzt Filmarr nur nach Rückfrage.

### Hermes

Die Schritte zu Hermes zeigen dieselben Teile wie Einstellungen → Hermes
([hermes.md](hermes.md#einrichten)): `lib/hermes/HermesAccess.svelte` (Schalter, Sprache,
Seerr-Konto, Token) und `lib/hermes/HermesReporting.svelte` (Rückmeldungen und Route). Der
Reiter besteht seitdem aus diesen beiden und der Liste der Werkzeuge.

Der **Skill** ist `docs/hermes/SKILL.md` aus dem Repo, beim Bauen in die Oberfläche übernommen
(`lib/setup/skill.ts`, `?raw`). Der Assistent bietet ihn als Datei `SKILL.md` an, nennt seine
Version und den Pfad `~/.hermes/skills/media/filmarr/SKILL.md`. Das `Dockerfile` kopiert die
Datei dafür neben das Frontend; `vite.config.ts` erlaubt sie dem Entwicklungsserver.

## Rundgang

### Wann er erscheint

- **Von selbst:** einmal auf der Übersicht, sobald mindestens ein Dienst verbunden ist und die
  Person ihn noch nicht gesehen hat. Nach dem Assistenten führt „Zur Übersicht“ also direkt in den
  Rundgang. Ohne Verbindung nicht: Dann ist der Assistent dran.
- **Von Hand, jederzeit:** im Menü des Kontos (unten links, am Handy der Kreis oben rechts)
  „Rundgang starten“.
- **Gesehen** ist er mit „Fertig“, „Überspringen“, dem Kreuz oder Esc. Danach bietet er sich nicht
  mehr von selbst an, auch nicht in einem anderen Browser.

### Die Karten

| Karte | Seite | Zeigt auf |
| --- | --- | --- |
| Ein kurzer Rundgang | bleibt, wo man ist | Mitte des Bildschirms |
| Übersicht | `/` | die vier Zahlen |
| Eingriffe | `/problems` | Eintrag in der Navigation (mit der Zahl) |
| Anfragen | `/requests` | Eintrag in der Navigation |
| Filme & Serien | `/titles` | Eintrag in der Navigation |
| Untertitel | `/subtitles` | Eintrag in der Navigation |
| Wiedergaben | `/playback` | Eintrag in der Navigation |
| Einstellungen | `/settings/connections` | die Reiter der Einstellungen |
| Das war’s | bleibt | das Konto (dort startet man ihn wieder) |

Der Rundgang geht selbst auf die Seite der Karte, dunkelt alles andere ab und rahmt das Teil ein,
um das es geht. Die Karte steht darunter, darüber oder daneben, wo Platz ist; am Handy meist
darunter. Klicks auf die Seite gehen während des Rundgangs nicht durch. Pfeiltasten gehen vor und
zurück, Esc beendet ihn.

Ein Teil ist im Code mit `data-tour="name"` markiert: die Einträge der Navigation mit
`nav-<seite>` (`navMark` in `lib/tour/steps.ts`, für breite und schmale Navigation), dazu
`overview-numbers`, `settings-tabs` und `account`. Fehlt das Teil, zählt nach 1,2 Sekunden das
nächste der Karte (meist der Eintrag der Navigation), nach 1,8 Sekunden steht die Karte in der
Mitte. Eine neue Seite für den Rundgang ist eine Karte in `tourSteps` mit Texten in beiden
Sprachen; `steps.spec.ts` prüft, dass es die Seite gibt und die Karte einen Eintrag der
Navigation als Rückfall hat.

## Am Konto gemerkt

Was eine Person gesehen oder beiseitegelegt hat, steht in `users.seen_hints` (Migration `0009`),
nicht im Browser. So kommt der Assistent auf einem anderen Gerät nicht wieder.

- `GET /api/v1/account`: `name`, `seen` (`setup` für den Assistenten, `tour` für den Rundgang)
  und `stored` (`false` für den API-Key, der kein Konto hat).
- `POST /api/v1/account/seen` mit `{"hints": ["setup"]}` fügt hinzu und nimmt nie etwas weg.
  Unbekannte Werte: 422. Ohne Konto (API-Key): 409 `{"code": "no_account"}`.
- Code: `core/users.py` (`Hint`, `seen_hints`, `mark_seen`), `api/v1/account.py`. Werte, die diese
  Version nicht kennt (von einer neueren), bleiben in der Spalte und werden nicht gemeldet.
- Die Oberfläche liest das Konto einmal je Anmeldung (`loadAccount` im Rahmen). Was seitdem als
  gesehen gilt, zählt sofort, auch wenn das Konto nicht antwortet; dann aber nur bis zum
  nächsten Laden der Seite.

## Von Claude gewählt

Nicht vorgegeben, bei Bedarf änderbar:

- Eigene Seite `/setup` im Rahmen der Oberfläche, kein Dialog über der Übersicht, damit lange
  Schritte (Webhook, Hermes) Platz haben. Kein Eintrag in der Seitenleiste.
- Reihenfolge Seerr, Radarr, Sonarr, Jellyfin, Download-Clients, Prowlarr, Bazarr, dann Hermes in
  drei Schritten; SABnzbd und qBittorrent teilen sich einen Schritt.
- Der Assistent erscheint nur auf der Übersicht von selbst, und nur bis er geschlossen oder
  beendet wurde. „Beiseitegelegt“ gilt je Person, nicht für die ganze Installation.
- Der Webhook ist im Assistenten gleich aufgeklappt, die Adresse von Filmarr wird für alle
  Dienste einmal getippt.
- Der Skill kommt aus der Oberfläche zum Herunterladen, statt dass man ihn aus dem Repo holt.
- Das Formular eines Dienstes steht im Assistenten in der Seite, nicht im Dialog.
- Der Rundgang hat neun Karten; Untertitel ist dabei, weil die Seite schon auf main war.
  Aktivität, Kalender, Statistik und System nennt nur die letzte Karte.
- Er bietet sich nur auf der Übersicht an und nur, wenn etwas verbunden ist; neu starten geht über
  das Menü des Kontos. Bau und Verhalten folgen dem Rundgang in AudioARR.

## Für den Probebetrieb offen

- Ein echter erster Start auf YAMS: Öffnet sich der Assistent nach dem Anlegen des Admins, und
  lassen sich alle Dienste damit verbinden? Folgt danach der Rundgang?
- Ob die vorgeschlagene Adresse von Filmarr für die Webhooks die ist, unter der die Dienste auf
  YAMS Filmarr erreichen.
- Ob die heruntergeladene `SKILL.md` in Hermes so ankommt, wie sie soll (Zeilenenden, Name).
- Die Demo-Welt kennt Seerrs Personenliste nicht; die Karte „Seerr-Konto für Anfragen“ zeigt dort
  einen Fehler. Am echten Seerr zu prüfen.
