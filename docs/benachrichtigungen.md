# Benachrichtigungen

Filmarr meldet den Admins, was im Verlauf geschieht: per Web-Push, E-Mail, Matrix, ntfy oder
Webhook (JSON von Filmarr oder Discord). Eingestellt wird das unter Einstellungen →
Benachrichtigungen. Unterprojekt FP-15, Issues #71 bis #73.

## Wie eine Nachricht entsteht

1. Ein Bereich schreibt ein Ereignis in den Verlauf (`core/events.py`, Tabelle `events`). Das
   ist die einzige Quelle. Wer etwas melden will, schreibt ein Ereignis.
2. Die Aufgabe `notify.collect` liest alle zehn Sekunden die Ereignisse nach ihrem Merker
   (Tabelle `notification_cursors`). Für jedes Ereignis, das ein Kanal hören will, stellt sie
   eine Aufgabe `notify.send` ein. Beim allerersten Start merkt sie sich nur das Ende des
   Verlaufs: Altes wird nie nachgeschickt, auch nicht, wenn ein Kanal später eingeschaltet wird.
3. `notify.send` baut die Nachricht erst beim Versand, mit den Einstellungen von diesem
   Augenblick (Sprache, Adresse für Links, Kanäle), und schickt sie über jeden Kanal, der sie
   will. Höchstens fünf Versuche, dazwischen etwa 30 Sekunden, 1, 2 und 4 Minuten.
4. Jede Zustellung steht im Protokoll (Tabelle `notification_deliveries`): Ereignis, Kanal,
   Empfänger, Status, letzter Fehler, Versuche. Ein neuer Versuch schickt nur, was noch nicht
   ankam.

Status im Protokoll: `sent` (angekommen), `failed` (nicht angekommen, wird wiederholt, solange
Versuche übrig sind) und `gone` (das Gerät hat Web-Push abbestellt und wurde gelöscht).

Fehlgeschlagene Aufgaben werden selbst zum Ereignis `job.failed`, sobald sie 30 Sekunden alt
sind, jede einmal. Ausgenommen sind die Aufgaben `notify.*`: Ein kaputter Kanal meldet sich
nicht endlos selbst. Seine Fehler stehen im Protokoll und auf der Systemseite.

Links in Nachrichten führen auf Seiten von Filmarr und nutzen die „eigene Adresse für Links“
aus den allgemeinen Einstellungen (`general.public_url`). Fehlt sie, haben die Nachrichten
keinen Link. Web-Push öffnet die Seite trotzdem, weil der Browser Filmarrs Adresse kennt.

Nachrichten enthalten nie Zugangsdaten oder Download-Links. Fehlertexte im Protokoll werden wie
im Log maskiert.

## Kanäle

Jeder Kanal hat einen Einstellungs-Abschnitt mit dem Schalter `enabled` („Verwenden“) und den
Gruppen, über die er Bescheid gibt (`groups`, unten). „Verbindung testen“ schickt eine echte
Testnachricht mit den Werten im Formular, gespeichert oder nicht, und auch bei ausgeschaltetem
Kanal.

| Kanal | Abschnitt | Felder (Pflicht **fett**) |
| --- | --- | --- |
| Web-Push | `push` | keine; braucht mindestens ein angemeldetes Gerät |
| E-Mail | `email` | **`host`**, `port` (587), `security` (`starttls`, `tls`, `none`), `username`, `password` (geheim), **`sender`**, **`to`** (mehrere mit Komma) |
| Matrix | `matrix` | **`homeserver_url`**, **`room`** (`!id:server` oder `#alias:server`), **`access_token`** (geheim) |
| ntfy | `ntfy` | **`url`** (`https://ntfy.sh`), **`topic`**, `token` (geheim, für geschützte Themen) |
| Webhook | `webhook` | **`url`** (geheim), `format` (`json` oder `discord`) |

Dazu der Abschnitt `notifications` mit `language` (`de` oder `en`) für alle Kanäle.

- **Web-Push** geht an die Browser, die ein Admin auf der Seite anmeldet. Filmarr braucht
  dafür keinen fremden Dienst: Das VAPID-Schlüsselpaar entsteht beim ersten Bedarf und liegt im
  Abschnitt `vapid`, der private Schlüssel verschlüsselt wie jedes Geheimnis. Dieser Abschnitt
  ist über die API nicht erreichbar. Angenommen werden nur Adressen der bekannten Push-Dienste
  (Google, Mozilla, Apple, Microsoft). Meldet ein Dienst, dass ein Gerät abbestellt hat (404
  oder 410), wird es gelöscht. Freigabe, Eingriff, Dienste und Fehler gehen mit hoher
  Dringlichkeit raus, damit das Handy sie nicht zurückhält.
  Auf dem iPhone: Filmarr in Safari öffnen, über „Teilen“ → „Zum Home-Bildschirm“ hinzufügen,
  die App vom Home-Bildschirm aus öffnen und dort unter Einstellungen → Benachrichtigungen
  „Diesen Browser anmelden“ wählen (iOS 16.4 oder neuer).
- **E-Mail**: Betreff „Filmarr: <Titel>“, Text, Link, Signatur. `starttls` für Port 587,
  `tls` für 465.
- **Matrix**: eine Nachricht (`m.text`, mit HTML-Fassung) im Raum, gesendet mit dem
  Zugangs-Token eines Kontos, das im Raum ist. Ein wiederholter Versuch derselben Nachricht
  erscheint nicht doppelt.
- **ntfy**: JSON an die Server-Adresse, mit Priorität und Emoji je Gruppe.
- **Webhook**: Die Adresse gilt als Geheimnis, weil Discord seinen Schlüssel hineinschreibt.
  Discord bekommt `{"content": "**Titel**\nText\nLink", "username": "Filmarr"}` (höchstens
  2000 Zeichen), alle anderen:

```json
{
  "source": "filmarr",
  "event": "connection.down",
  "group": "service",
  "title": "Dienst ausgefallen",
  "message": "Radarr ist nicht erreichbar",
  "link": "https://filmarr.example.org/settings/connections"
}
```

`link` ist `null`, wenn die eigene Adresse fehlt. Jede Antwort außer 2xx gilt als Fehler, auch
eine Weiterleitung.

## Regeln

Je Kanal wählt der Admin die Gruppen, über die dort Bescheid gegeben wird:

| Gruppe | Beispiele | Vorgabe |
| --- | --- | --- |
| `available` | Film, Staffel oder neue Folgen sind in Jellyfin angekommen | an |
| `approval` | Eine Anfrage in Seerr wartet auf Freigabe | an |
| `attention` | Ein Eingriff ist nötig (Import hängt, Download fehlgeschlagen) | an |
| `service` | Ein Dienst ist ausgefallen oder wieder da | an |
| `error` | Eine Aufgabe von Filmarr ist fehlgeschlagen | an |
| `activity` | Alltägliches: Anfrage angelegt, Download gestartet | aus |
| `summary` | Die [Wochenübersicht](#wochenübersicht), wenn sie eingeschaltet ist | an |

## Ereignisse

| Ereignis | Gruppe | Titel | Link |
| --- | --- | --- | --- |
| `job.failed` | `error` | Aufgabe fehlgeschlagen | `/system` |
| `connection.down` | `service` | Dienst ausgefallen | `/settings/connections` |
| `connection.up` | `service` | Dienst wieder da | `/settings/connections` |
| `title.added` | `activity` | Titel hinzugefügt | `/titles/<id>` |
| `title.removed` | `activity` | Titel entfernt | `/titles/<id>` |
| `request.created` | `approval`, wenn die Anfrage wartet, sonst `activity` | Neue Anfrage | `/titles/<id>` |
| `request.approved` | `activity` | Anfrage freigegeben | `/titles/<id>` |
| `request.declined` | `activity` | Anfrage abgelehnt | `/titles/<id>` |
| `request.failed` | `attention` | Anfrage fehlgeschlagen | `/titles/<id>` |
| `release.grabbed` | `activity` | Gefunden | `/titles/<id>` |
| `download.failed` | `attention` | Download fehlgeschlagen | `/titles/<id>` |
| `title.imported` | `activity` | Importiert | `/titles/<id>` |
| `title.available` | `available` | Jetzt in Jellyfin | `/titles/<id>` |
| `subtitles.complete` | `activity` | Untertitel vollständig | `/titles/<id>` |
| `problem.opened` | `attention`; nicht bei fehlgeschlagenem Download, fehlgeschlagener oder wartender Anfrage und ausgefallener Verbindung (die melden schon `download.failed`, `request.failed`, `request.created`, `connection.down`) | Eingriff nötig | `/problems` |
| `problem.reopened` | `attention`, nur wenn die Zeit des Zurückstellens um ist | Eingriff wieder offen | `/problems` |
| `problem.healed` | `attention` | Hängender Download ersetzt | `/titles/<id>`, ohne Titel `/problems` ([eingriffe.md](eingriffe.md#hängende-downloads-selbst-ersetzen)) |
| `problem.resolved` | `activity` | Eingriff erledigt | `/problems` |
| `action.import_started`, `action.import_retried`, `action.release_grabbed`, `action.download_removed`, `action.search_started`, `action.file_replaced`, `action.library_scanned`, `action.subtitles_searched`, `action.subtitle_downloaded`, `action.indexer_tested` | `activity` | was getan wurde („Download entfernt“ …) | `/problems` |
| `action.subtitle_providers_reset` | `activity` | Untertitel-Anbieter zurückgesetzt | `/subtitles` ([untertitel.md](untertitel.md)) |
| `quality.synced` | `activity` | Qualitätsregeln abgeglichen | `/settings/quality` ([qualitaet.md](qualitaet.md#verlauf-und-benachrichtigungen)) |
| `quality.applied` | `activity` | Profil auf Titel angewendet | `/settings/quality` ([qualitaet.md](qualitaet.md#verlauf-und-benachrichtigungen)) |
| `summary.weekly` | `summary` | Wochenübersicht | `/problems`, wenn etwas auf eine Entscheidung wartet, sonst `/` ([unten](#wochenübersicht)) |

Ein Ereignis, das hier nicht steht, wird nicht gemeldet. Den Text unter dem Titel liefert die
Spalte `message` des Ereignisses, wenn das Ereignis keine eigene Funktion dafür hat. Diese
Spalte ist deutsch: Ein Bereich, dessen Nachrichten auch auf Englisch lesbar sein sollen,
baut den englischen Text mit `describe` aus `data` (Beispiel: `events/connections.py`, das den
Dienst aus `kind` oder `name` nimmt).

### So meldet ein Bereich seine Ereignisse an

1. Datei `backend/src/filmarr/core/notifications/events/<bereich>.py` anlegen, keine
   gemeinsame Liste ändern.
2. Darin `EVENTS = (EventSpec("bereich.vorgang", Group.ATTENTION, Localized(de="…", en="…"),
   link="/seite"),)` aus `core/notifications/catalog.py`.
3. Text und Link hängen vom Ereignis ab? `describe=funktion(event, language) -> Description`
   gibt Text, Link und notfalls eine andere Gruppe zurück, `None` meldet es nicht.
4. Das Ereignis selbst schreibt der Bereich wie bisher mit `record(...)`, ohne Zugangsdaten
   und Download-Links.
5. Den Eintrag in die Tabelle oben aufnehmen und einen Test für Titel und Text schreiben
   (Beispiel: `backend/tests/notifications/test_catalog.py`).

## Wochenübersicht

Einmal pro Woche eine Nachricht statt vieler kleiner (FP-15.4, #74). Eingestellt unter
Einstellungen → Benachrichtigungen, Karte „Wochenübersicht“ (Abschnitt `summary`):

| Feld | Vorgabe | Bedeutung |
| --- | --- | --- |
| `enabled` | aus | „Wochenübersicht schicken“ |
| `day` | `monday` | Wochentag (`monday` bis `sunday`) |
| `time` | `08:00` | Uhrzeit `HH:MM` in der Zeitzone des Servers (`TZ` des Containers) |

**Inhalt**, immer für die sieben Tage davor; wer etwas angefragt hat, steht mit dem Namen der
Person da ([personen.md](personen.md)):

- **Neu in Jellyfin**: Filme und Serien mit dem Ereignis `title.available` in der Woche, je
  Titel eine Zeile, bei Serien mit den Staffeln, die kamen.
- **Hängt seit mehr als einer Woche**: freigegebene Anfragen, die älter als sieben Tage und
  nicht in Jellyfin sind, mit ihrem Stand („wird geladen“, „gesucht, noch nichts gefunden“ …).
  Nicht darin: was auf seinen Erscheinungstag wartet (`upcoming`), was einen offenen Eingriff
  hat (steht unter „Wartet“) und was in dieser Woche in Jellyfin ankam.
- **Wartet auf eine Entscheidung**: Anfragen, die auf Freigabe warten, und die offenen
  Eingriffe ([eingriffe.md](eingriffe.md)) mit ihrem Grund in einem Satz. Zurückgestellte
  Eingriffe stehen nicht darin.

Je Liste höchstens acht Zeilen, dann „und N weitere“. Eine leere Übersicht wird nicht
verschickt. Die Nachricht führt auf `/problems`, solange etwas auf eine Entscheidung wartet,
sonst auf die Übersicht.

**Wann:** Die Aufgabe `notify.summary` sieht alle fünf Minuten nach, ob Wochentag und Uhrzeit
gekommen sind. Wer die Übersicht einschaltet oder Tag oder Uhrzeit ändert, bekommt nie sofort
eine: Filmarr merkt sich nur den nächsten Termin (Tabelle `notification_cursors`, Zeile
`summary`). War Filmarr zum Termin aus, geht sie einmal nach dem Start raus. Die Karte zeigt den
nächsten Termin in der Zeitzone des Servers, über welche Kanäle sie geht und wann die letzte
rausging.

**Versand:** Die Übersicht wird zum Ereignis `summary.weekly` im Verlauf (die Listen stehen in
`data`) und geht danach den Weg jeder Nachricht: `notify.collect` und `notify.send`, Protokoll in
`notification_deliveries`, ein neuer Versuch schickt nur an die Kanäle, bei denen sie nicht
ankam. Sie geht über jeden eingeschalteten Kanal, der die Gruppe „Wochenübersicht“ in seinen
Regeln hat; neue Kanäle haben sie, ein Kanal, dessen Regeln schon gespeichert waren, bekommt sie
erst mit dem Häkchen. Der Text wird beim Versand in der Sprache der Benachrichtigungen
geschrieben. Wie alle `notify.*`-Aufgaben wird `notify.summary` nie zu `job.failed`.

**Hermes bekommt sie nicht.** Der Kanal `hermes` meldet je Anfrage der Person, die fragte
([hermes.md](hermes.md#rückmeldungen)); die Wochenübersicht ist für die Admins und nennt die
Anfragen aller Personen. Sie hat dort keine Art von Rückmeldung, also lässt der Kanal sie aus.

**„Jetzt eine senden“** schickt sofort eine, auch eine leere, und lässt den Termin, wie er ist.
Die Karte zeigt danach den Text, der rausging. Hat kein Kanal die Übersicht, wird nichts
geschrieben und die Karte zeigt nur, wie sie aussähe. In der Demo-Welt (`FILMARR_DEMO=1`) wird
nie etwas geschrieben oder verschickt, auch nicht zum Termin; die Karte zeigt nur den Text.

Code: `core/notifications/summary.py` (Inhalt, Texte, Termin), `core/notifications/events/
summary.py` (die Nachricht), `jobs/handlers/summary.py`, `api/v1/notification_summary.py`,
Abschnitt `core/settings/sections/summary.py`; im Frontend `lib/notifications/summary.ts` und
`SummaryPlan.svelte`.

## Ein Kanal mit eigenen Regeln (Platz für Hermes)

Die Kanäle liegen in `backend/src/filmarr/channels/`, ein Modul je Kanal, gefunden von selbst.
Ein Modul bietet `build(tools: ChannelTools) -> Channel`. Ein `Channel`
(`core/notifications/channel.py`) hat einen `name` und zwei Methoden:

- `wants(event, look) -> bool`: Will der Kanal dieses Ereignis? Wird beim Lesen gefragt.
- `deliveries(event, look) -> [Delivery(recipient, title, send)]`: Was er beim Versand
  schickt, je Empfänger eine Zustellung. `recipient` ist frei (`admins`, `device:3`,
  `hermes`) und steht so im Protokoll. `send()` wirft `IntegrationError`, wenn die Nachricht
  nicht ankam, und `RecipientGoneError`, wenn es den Empfänger nicht mehr gibt.

`look` enthält Sitzung, Einstellungen, Zeit, Sprache, Adresse für Links und die fertige
Nachricht aus dem Katalog (`look.message`, `None` für Ereignisse ohne Eintrag). Ein Kanal
wie Hermes kann also auch Ereignisse ohne Eintrag schicken und eigene Texte bauen. Die
Versuche, das Protokoll und „nur schicken, was noch nicht ankam“ übernimmt der Versand. Die
fünf Kanäle der Admins teilen sich `AdminChannel` in `channels/__init__.py` und erscheinen auf
der Seite. Ein Kanal, der nicht davon erbt, erscheint dort nicht.

So ein Kanal ist `channels/hermes.py`: die Rückmeldungen an Hermes, mit eigenem Abschnitt
`hermes_reports` und eigenem Platz unter Einstellungen → Hermes. Welche Ereignisse er schickt,
steht in [hermes.md](hermes.md#rückmeldungen); im Protokoll steht er als Kanal `hermes` mit dem
Empfänger `hermes`.

## Die Seite

Einstellungen → Benachrichtigungen (`frontend/src/routes/settings/notifications/`, Bausteine in
`frontend/src/lib/notifications/`):

- **Kanäle**: Überblick mit Zustand je Kanal (aus, bereit, unvollständig mit den fehlenden
  Feldern) und Sprung zum Formular.
- **Sprache der Nachrichten**, darunter, wohin Links führen, oder der Hinweis, dass unter
  „Allgemein“ die Adresse von Filmarr fehlt.
- **Ein Formular je Kanal** mit „Verwenden“, „Speichern“ und „Verbindung testen“. Ist ein
  eingeschalteter Kanal unvollständig, steht im Formular, was fehlt.
- **Web-Push**: „Diesen Browser anmelden“ (fragt nach der Erlaubnis), die Liste der Geräte mit
  „Abmelden“, „Dieser Browser“ markiert den eigenen. Auf iPhone und iPad sagt die Seite, dass nur
  die installierte App Push bekommt.
- **Regeln**: eine Zeile je Gruppe, eine Spalte je Kanal; am Handy je Kanal ein Kasten mit den
  Gruppen. Gespeichert wird nur, was sich geändert hat.
- **Protokoll**: alle Zustellungen oder nur die fehlgeschlagenen, mit Fehler und Versuchen,
  ältere zum Nachladen. Testnachrichten stehen nicht darin, sie gehören zu keinem Ereignis.

Den Push-Teil des Service Workers enthält `frontend/src/service-worker/push.ts`: Er zeigt die
Nachricht und öffnet beim Antippen ihre Seite (nur Seiten von Filmarr). Der Service Worker
speichert nichts zwischen.

## API

Alles unter `/api/v1/notifications`, nur für Admins (wie alle Routen).

| Aufruf | Zweck |
| --- | --- |
| `GET /channels` | Kanäle in der Reihenfolge der Seite: `name`, `enabled`, `groups`, `unready` (leere Pflichtfelder, `devices` für Web-Push ohne Gerät) |
| `POST /channels/{name}/test` | Testnachricht mit den Werten im Körper (wie eine Änderung des Abschnitts, nichts wird gespeichert); Antwort `{ok, message}`, 404 für unbekannte Kanäle, 422 für falsche Werte |
| `GET /events` | Alle meldbaren Ereignisse mit Gruppe und Titel in beiden Sprachen |
| `GET /deliveries` | Protokoll, neueste zuerst; Filter `status` (`sent`, `failed`, `gone`), `limit` (bis 500), `offset` |
| `GET /push` | Öffentlicher VAPID-Schlüssel und angemeldete Geräte (mit `endpoint`, damit die Seite den eigenen Browser erkennt) |
| `POST /push/devices` | Diesen Browser anmelden (`PushSubscription.toJSON()` und `device`); 201, 422 für unbekannte Push-Dienste |
| `POST /push/devices/remove` | Den Browser mit dieser `endpoint` abmelden (204, auch wenn unbekannt) |
| `DELETE /push/devices/{id}` | Ein Gerät aus der Liste abmelden; 404, wenn es keines gibt |
| `GET /summary` | Wochenübersicht: `enabled`, nächster Termin `next_at`, Zeitzone `zone`, letzte `last_at`, `channels` (die sie bekommen), `demo` |
| `POST /summary/send` | Jetzt eine senden; Antwort `sent`, `channels`, `demo` und der Text (`title`, `text`) in der Sprache der Benachrichtigungen |

Die Kanäle selbst werden über `/api/v1/settings/<abschnitt>` geändert.

## Von Claude gewählt

Diese Punkte standen nicht im Auftrag und sind änderbar:

- `notify.collect` ist eine Aufgabe, die so lange lebt wie Filmarr: Nach jedem Blick in den
  Verlauf kommt sie in zehn Sekunden wieder (`RetryLater`), damit die Tabelle `jobs` nicht alle
  zehn Sekunden eine Zeile mehr bekommt. Der Zeitplan (jede Minute) holt sie nur zurück, wenn
  sie endet. Ist er auf der Systemseite abgeschaltet, hört sie nach dem nächsten Blick auf.
- Je Blick höchstens 500 Ereignisse, der Rest beim nächsten.
- Die Kanäle liegen im eigenen Paket `channels/`, das wie `connections.py` fertige Adapter
  bauen darf ([architektur.md](architektur.md)).
- Ein Kanal, der beim Vorbereiten abbricht, zählt als nicht angekommen; die anderen Kanäle
  schicken trotzdem.
- Absender für Web-Push (`sub` von VAPID): die eigene Adresse, wenn sie mit `https://`
  beginnt, sonst die Absenderadresse der E-Mails, sonst `mailto:filmarr@localhost`.
- Die Testnachricht hat ihre eigene Gruppe, die man nicht abwählen kann. Ihr Link führt auf
  diese Seite.
- Fehlertexte stehen auf Englisch da, wie bei allen Adaptern.
- Auf der Seite: Überblick der Kanäle oben, Regeln als Tabelle (am Handy je Kanal ein Kasten),
  das Protokoll mit 50 Einträgen je Seite. Die Gruppen stehen nicht im Formular eines Kanals,
  sondern nur in den Regeln.
- Der Service Worker übernimmt sofort (`skipWaiting`, `clients.claim`), weil er nichts
  zwischenspeichert, was ein älterer noch ausliefern könnte.
- Wochenübersicht (#74): Wartet = Freigaben und offene Eingriffe, Hängt = alte Anfragen ohne
  Eingriff, damit nichts doppelt steht; Titel, die auf ihren Erscheinungstag warten oder in der
  Woche ankamen, hängen nicht. Eigene Gruppe in den Regeln, als Vorgabe an. Hermes bekommt sie
  nicht. Vorgabe Montag 08:00. Ohne Kanal schreibt „Jetzt eine senden“ nichts. Web-Push zeigt
  den Anfang des Texts, eine Kurzfassung gibt es nicht.

## Für den Probebetrieb offen

Was sich erst am echten Dienst zeigt:

- **E-Mail**: Port und Verschlüsselung (587 mit `starttls` oder 465 mit `tls`), ob die
  Absenderadresse zum Konto passen muss, ob die Mail im Spam landet.
- **Matrix**: Token eines eigenen Kontos für Filmarr, das im Raum ist; ob ein Alias aufgelöst
  wird. In einem verschlüsselten Raum kommen Filmarrs Nachrichten unverschlüsselt an, Element
  markiert sie dann.
- **ntfy**: eigener Server oder `ntfy.sh`, Token für ein geschütztes Thema, Priorität und
  Emoji in der App.
- **Web-Push**: Chrome und Firefox am Rechner, Chrome unter Android. Auf dem iPhone nur in der
  installierten App (zum Home-Bildschirm hinzugefügt, iOS 16.4 oder neuer); Apple verlangt
  einen gültigen Absender. Ob die Dringlichkeit ein schlafendes Handy weckt.
- **Discord**: ob lange Texte und Links so aussehen wie gedacht.
- **Wochenübersicht**: ob sie in Mail, Matrix, ntfy und Discord gut lesbar ist (Discord
  kürzt auf 2000 Zeichen), ob der Termin mit `TZ` des Containers stimmt.
- **Installierte App**: ob Symbol, Name und Farben auf dem Home-Bildschirm so aussehen wie
  gedacht (Manifest `frontend/static/manifest.webmanifest`, Symbole in `static/icons/`).
