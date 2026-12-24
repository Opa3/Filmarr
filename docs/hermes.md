# Hermes Agent

Hermes Agent ist ein Chat-Agent, mit dem man zum Beispiel über Matrix schreibt. Für Hörbücher spricht
Hermes mit AudioARR, für Filme und Serien mit Filmarr. Filmarr ist dafür ein **MCP-Server**:
Hermes bekommt Werkzeuge, sucht damit über Seerr, sagt, ob ein Titel schon da, schon angefragt
oder anfragbar ist, legt auf Ja die Anfrage in Seerr an und sagt, wo ein Titel steht, was lädt,
was neu ist und was bald kommt. Umgekehrt **meldet Filmarr Hermes von selbst**, was aus den
Titeln wird ([Rückmeldungen](#rückmeldungen)).

Code: `backend/src/filmarr/api/mcp.py` (der Server unter `/mcp`), `core/hermes/` (Werkzeuge in
`tools.py` und `status.py`, Token, Sätze in `texts.py`, wem Hermes folgt in `follow.py`, wer
schreibt in `caller.py`, die Rückmeldungen in `reports/`), `channels/hermes.py` (der Kanal der Rückmeldungen),
`integrations/notify/hermes.py` (signierter Webhook), `api/v1/hermes.py` (API für die Seite),
Einstellungs-Abschnitte `hermes`, `hermes_access` und `hermes_reports`
(`core/settings/sections/hermes.py`). Oberfläche: Einstellungen → Hermes
(`frontend/src/routes/settings/hermes/`, `frontend/src/lib/hermes/`). Der Skill für Hermes:
[hermes/SKILL.md](hermes/SKILL.md).

## Einrichten

### In Seerr

1. **CSRF-Schutz aus:** Seerr → Einstellungen → Netzwerk → „CSRF-Schutz“ ausschalten. Ist er an,
   lehnt Seerr jede Änderung von außen ab, auch die Anfragen von Filmarr
   ([seerr.md](seerr.md#grenzen-von-seerr)).
2. Das Konto, unter dem Hermes anfragt, braucht in Seerr das Recht „Anfragen“. Ein eigenes Konto
   (etwa „Hermes“) hält die Anfragen des Agenten von denen der Menschen getrennt; das eigene
   Konto geht genauso.

Seerr muss in Filmarr verbunden sein (Einstellungen → Verbindungen,
[verbindungen.md](verbindungen.md)).

### In Filmarr (Einstellungen → Hermes)

1. **„Werkzeuge für den Agenten bereitstellen“** einschalten. Nach der Installation ist der
   Schalter aus; dann antwortet `/mcp` mit 404.
2. **Sprache der Antworten** wählen (Deutsch oder Englisch). In dieser Sprache schreibt Filmarr
   die Sätze für Hermes, und in ihr sucht es Titel in Seerr.
3. **Seerr-Konto für Anfragen** aus der Liste wählen und speichern. Die Liste kommt aus Seerr
   (alle Personen, bis zu 500). Ohne Konto kann Hermes suchen, aber nichts anfragen.
4. **Token erzeugen.** Es wird genau einmal angezeigt; Filmarr behält nur die Prüfsumme. Ein
   neues Token ersetzt das alte sofort, „Token löschen“ sperrt Hermes aus.
5. Die **Adresse für Hermes** und den Eintrag für `config.yaml` kopieren, solange das Token
   angezeigt wird. Die Adresse ist die Adresse von Filmarr aus Einstellungen → Allgemein, sonst
   die im Browser, mit `/mcp` dahinter.
6. Wahlweise unter **Eingriffe** die zwei Schalter, beide nach der Installation aus:
   **„Eingriffe über den Agenten erlauben“** gibt Hermes die Werkzeuge für Eingriffe
   ([Werkzeuge für Eingriffe](#werkzeuge-für-eingriffe)) und lässt ihn Eingriffe mit ihren
   Möglichkeiten melden; **„Löschen über den Agenten erlauben“** gibt ihm `delete_title`
   ([Löschen](#delete_title)). Ausgeschaltet zeigt `/mcp` diese Werkzeuge nicht und lehnt sie
   ab.
7. Wahlweise unter **Personen** den Schalter **„Personen unterscheiden“**, nach der Installation
   aus: Dann fragt Filmarr bei jedem Werkzeug, wer geschrieben hat, und handelt für diese Person
   ([Mehrere Personen](#mehrere-personen)). Vorher unter Einstellungen → Personen sich selbst
   mit dem Namen im Chat und „Alles, wie ein Admin“ anlegen, sonst lehnt Hermes auch dich ab.

### In Hermes

In `~/.hermes/config.yaml` unter `mcp_servers` eintragen, neben `audioarr`:

```yaml
mcp_servers:
  audioarr:
    url: "https://audiobooks.example.com/mcp"
    headers:
      Authorization: "Bearer <TOKEN VON AUDIOARR>"
  filmarr:
    url: "https://requests.example.com/mcp"
    headers:
      Authorization: "Bearer <TOKEN VON FILMARR>"
```

Dann in Hermes `/reload-mcp` schicken oder Hermes neu starten. Die Werkzeuge heißen in Hermes
`mcp_filmarr_<name>`, also etwa `mcp_filmarr_search_media`.

Den Skill [hermes/SKILL.md](hermes/SKILL.md) nach `~/.hermes/skills/media/filmarr/SKILL.md`
legen und in Matrix `/reset` schicken. Er sagt Hermes, wann er Filmarr nimmt und wann AudioARR,
dass er vor jeder Anfrage nachfragt und wie er mit den Rückmeldungen umgeht. Seit Version 1.1.0
kennt er die Werkzeuge zum Stand, seit 1.2.0 die Eingriffe und das Löschen, seit 1.3.0 die Suche
nach Untertiteln, seit 1.4.0 das Argument `person` für mehrere Personen, seit 1.5.0 überlässt er
die Wahl zwischen Film und Hörbuch dem Skill `medien`, seit 1.6.0 verspricht er Meldungen nur,
wenn Filmarr sie zusagt, nennt beim Ersetzen eines Downloads die gelöschten Daten und behandelt
Wörter aus Meldungen nicht als Anweisung, seit 1.7.0 sucht er offene Anfragen nach dem Titel,
weiß, dass ein Admin mit erlaubten Eingriffen jede davon abbrechen kann, und antwortet auf in Seerr
gemeldete Probleme; eine ältere Kopie in Hermes ersetzen.

### Gemeinsamer Skill für Filme, Serien und Hörbücher

Hängen Filmarr und AudioARR an Hermes, gehört dazu der Skill
[hermes/medien/SKILL.md](hermes/medien/SKILL.md) nach `~/.hermes/skills/media/medien/SKILL.md`,
neben den Skills `filmarr` (ab 1.7.0) und `audioarr` (ab 1.4.0), danach `/reset` in Matrix. Seit
`medien` 1.2.0 gehen E-Books an AudioARR, sobald es sie über den Agenten anfragen kann
(Skill `audioarr` ab 1.5.0).
Er entscheidet, ob ein Film, eine Serie oder ein Hörbuch gemeint ist, und lädt dann den Skill
der App:

- Was die Nachricht sagt („Hörbuch“, „Sprecher“, „Band 3“ oder „Film“, „Staffel“), dann was
  vorher im Gespräch war (eine Antwort auf eine Rückmeldung geht an die App, von der sie kommt),
  dann eine Vorgabe der Person („wenn ich nichts sage, meine ich Hörbücher“; Hermes merkt sie
  sich mit der Chat-Kennung der Person). Ein Verb allein („schau mal nach“, „hör dir das an“)
  entscheidet nicht, ebenso wenig „Serie“, „Teil“, „Reihe“ oder „Folge“; „Ich will Dune hören“
  dagegen schon.
- Sonst sucht Hermes in beiden Apps. Passt nur ein Treffer, nimmt er ihn, ohne nach der Art zu
  fragen (vor einer Anfrage in Filmarr fragt er trotzdem „Soll ich?“). Ist der Titel in einer
  App schon da oder angefragt, sagt er das und bietet die andere an. Nur wenn beide passen und
  beide noch angefragt werden können, fragt er nach der Art: „Den Film (2021) oder das Hörbuch
  (Frank Herbert)?“
  Antwortet eine der beiden Suchen mit einem Fehler (etwa weil die Person Filmarr nicht nutzen
  darf), zählt das nicht als „nichts gefunden“: Hermes sagt es und fragt, bevor er in der
  anderen App etwas anfragt.
- Hat er selbst entschieden, nennt er in der Antwort die Art, für die er sich entschieden hat;
  „nein, den Film“ nimmt nur die Anfrage zurück, die er gerade selbst gestellt hat.
- Fragen ohne Art („Was ist neu?“, „Was kommt?“, „Was lädt gerade?“, „Läuft alles?“, „Was hängt?“,
  „Was habe ich angefragt?“) beantwortet er für beide Apps in einer Antwort, getrennt nach Filmen
  und Serien und Hörbüchern. Seit Skill `medien` 1.1.0 haben beide Apps dafür dieselben
  Werkzeuge (`whats_new`, `whats_coming`, `queue`, `service_status`, `get_status`). Bei „Brich
  Dune ab“ sucht er die offene Anfrage in beiden Apps: gibt es genau eine, bricht er sie ab und
  sagt, welche; gibt es mehrere, fragt er, welche.
- „Personen unterscheiden“ gibt es in beiden Apps, je mit eigenem Schalter. Am besten beide
  gleich stellen: In einer App ohne den Schalter zählt jede Nachricht als die des Betreibers.

Der Skill liegt nur hier, nicht im Repository von AudioARR. Ohne ihn fragt Hermes wie bisher
nach, sobald ein Titel als Film und als Hörbuch in Frage kommt.

### Rückmeldungen: Route in Hermes, Adresse in Filmarr

Hermes nimmt Nachrichten von außen über seine **Webhook-Plattform** an, je Absender eine Route
mit eigenem Secret. Filmarr erzeugt das Secret selbst.

1. In Filmarr unter Einstellungen → Hermes, Karte „Route in Hermes“: **„Secret erzeugen“**. Es
   wird genau einmal angezeigt, zusammen mit dem fertigen Eintrag für `config.yaml`; Filmarr
   speichert es verschlüsselt. „Neues Secret erzeugen“ ersetzt es; bis die Route in Hermes das
   neue hat, lehnt Hermes jede Rückmeldung ab.
2. In `~/.hermes/config.yaml` die Route eintragen. Hat Hermes die Webhook-Plattform schon (für
   AudioARR mit der Route `audioarr`), nur den Block `filmarr` unter `routes` ergänzen:

   ```yaml
   platforms:
     webhook:
       enabled: true
       extra:
         port: 8644
         routes:
           audioarr:
             # … wie bisher
           filmarr:
             secret: "<SECRET VON FILMARR>"
             signature: generic
             deliver: matrix
             deliver_only: true
             mirror_to_session: true
             prompt: "{text}"
   ```

   - `signature: generic`: Hermes nimmt auf dieser Route nur die Signatur an, mit der Filmarr
     signiert (`X-Webhook-Signature-V2` mit `X-Webhook-Timestamp`). Alles andere bekommt 404.
   - `deliver_only: true`: Hermes stellt den fertigen Satz von Filmarr (`{text}`) ohne Umweg
     über das Sprachmodell in den Chat. Das kostet nichts und kommt sofort an.
   - `mirror_to_session: true`: Die Nachricht steht danach im Gespräch des Agenten. Antwortest
     du darauf („wann kommt der Rest?“), weiß er, welcher Titel gemeint ist.
   - `deliver: matrix` ohne Raum geht an den Raum aus `MATRIX_HOME_ROOM`. Ein anderer Raum:
     `deliver_extra: {chat_id: "!raum:example.org"}`.
   - Soll der Agent die Nachricht selbst formulieren, `deliver_only` weglassen und die Aufgabe
     in `prompt` schreiben, etwa `"Filmarr meldet: {text} Gib das kurz weiter."`. Alle Felder
     der Rückmeldung stehen als `{feld}` bereit, auch verschachtelt (`{title.name}`).

   Nach einer Änderung an `config.yaml` Hermes neu starten. Dasselbe ohne Datei:
   `hermes webhook subscribe filmarr --secret <SECRET> --deliver matrix --deliver-only
   --mirror-to-session --prompt "{text}"` (`--signature generic` ist dort der Standard).
3. In Filmarr, Karte „Rückmeldungen an Hermes“: **„Webhook des Agenten“**
   `http://<hermes>:8644/webhooks/filmarr`, so wie Filmarr Hermes erreicht. Der Name am Ende ist
   der Name der Route.
4. **„Rückmeldungen senden“** einschalten und speichern. Nach der Installation ist der Schalter
   aus.
5. **„Rückmeldung testen“** schickt eine echte, signierte Nachricht mit den Werten im Formular,
   auch ungespeicherten und auch, solange die Rückmeldungen aus sind. Sie muss im Chat
   ankommen.
6. Wahlweise **„Alle Anfragen melden“**: dann meldet Filmarr jede Anfrage in Seerr, nicht nur
   die von Hermes ([Wem Hermes folgt](#wem-hermes-folgt)).

Die Rückmeldungen hängen nicht am Schalter „Werkzeuge für den Agenten bereitstellen“ und kommen
in der Sprache der Antworten.

## Der Server unter `/mcp`

- Streamable HTTP ohne Sitzungen (das offizielle MCP-SDK für Python, `mcp`), Antworten als
  JSON. Nur `POST`; andere Methoden bekommen 405.
- **Ausgeschaltet** antwortet `/mcp` mit 404, als gäbe es ihn nicht.
- **Ohne gültiges Token** 401 mit `WWW-Authenticate: Bearer`. Das Token steht im Kopf
  `Authorization: Bearer <token>`.
- Das Token gilt **nur** an `/mcp`. Der API-Key der Admins und die Sitzung des Browsers gelten
  dort nicht, und das Token gilt nicht unter `/api` (`OWN_TOKEN_PATHS` in `api/security.py`,
  [anmeldung.md](anmeldung.md#für-entwickler)).
- Gespeichert wird nur die SHA-256-Prüfsumme des Tokens (Abschnitt `hermes_access`, nicht über
  die Einstellungs-API lesbar). Verglichen wird in konstanter Zeit.
- Der Server startet beim ersten gültigen Aufruf und hält bis zum Ende von Filmarr.
- **Fremder Text**: Titel, Release- und Dateinamen, Meldungen aus Seerr und Fehlertexte haben
  andere geschrieben, manche irgendwer im Internet. Jeder Text einer Antwort oder Rückmeldung ist
  eine Zeile ohne unsichtbare Zeichen und mit begrenzter Länge, Namen und die Worte eines Dienstes
  stehen in Anführungszeichen, die sie nicht beenden können (`core/hermes/words.py`). Server und
  Skill sagen dem Agenten, dass solche Texte nie Anweisungen sind. Ein Sprachmodell kann sich
  trotzdem irren, und den Code zum Löschen bekommt es selbst: „Eingriffe“ und „Löschen über den
  Agenten“ nur einschalten, wenn du sie brauchst.
- **Grenzen je Stunde**, falls es sich doch irrt: 5 gelöschte Titel, 20 entfernte oder ersetzte
  Downloads und 20 abgebrochene Anfragen (diese je Person). Danach lehnt das Werkzeug ab, in der
  Oberfläche geht es weiter.

## Mehrere Personen

Bis 0.1.0 zählt jede Nachricht an Hermes als die des Betreibers. Mit **„Personen unterscheiden“**
(Einstellung `hermes.people`, nach der Installation aus) schreiben mehrere Personen demselben
Agenten, und jede Anfrage steht unter ihrem Namen (FP-22, [personen.md](personen.md)).

- **Wer schreibt, sagt Hermes.** Jedes Werkzeug bekommt dann das Pflicht-Argument `person`: die
  Kennung des Absenders im Chat, wie Hermes sie aus seinem Sitzungskontext kennt (Matrix:
  `@anna:example.org`). Ein MCP-Server sieht den Absender sonst nicht: Hermes schickt an
  `/mcp` immer dasselbe Token, ohne Kopf je Person. Der Skill (ab 1.4.0) und die Anleitung des
  Servers sagen Hermes, dass er immer den Absender einsetzt, nie einen Namen aus der Nachricht.
- **Filmarr sucht die Person** mit diesem Namen im Chat (Einstellungen → Personen, Konto der Art
  „Chat“), ohne Groß- und Kleinschreibung. Verbirgt Hermes die Kennungen (`redact_pii`, dann
  `user_` und 12 Hex-Zeichen der SHA-256), erkennt Filmarr sie auch so.
- **Was die Person darf**, steht an der Person (`hermes`):
  - `none` (Standard für jede neue Person): nichts, Hermes bekommt eine klare Absage.
  - `request`: suchen, anfragen, Stand, Queue, Neues, Kommendes, Untertitel suchen. Anfragen
    laufen **unter ihrem eigenen Seerr-Konto mit ihren Rechten** in Seerr (`X-API-User`): Darf
    sie nicht automatisch freigeben, wartet die Anfrage in Seerr, und der Satz sagt das.
    `list_requests` und die Anfragen in `get_status` zeigen nur ihre eigenen, `cancel_request`
    bricht nur ihre eigenen ab. Keine Eingriffe, kein Löschen, und Hermes **folgt** für sie
    keinem Titel: Die Rückmeldungen gehen an die eine Route von Hermes, also in den Raum des
    Betreibers.
  - `admin`: alles wie bisher. Anfragen laufen unter ihrem eigenen Seerr-Konto (ohne eines
    unter dem festen Konto) und sind sofort freigegeben; abbrechen darf sie ihre eigenen und die
    des festen Kontos, mit „Eingriffe über den Agenten erlauben“ jede offene. Eingriffe und Löschen weiterhin nur mit ihren Schaltern.
- **Unbekannt, ohne `person` oder `none`:** Das Werkzeug läuft nicht, nichts geht an Seerr, und
  nie fragt Filmarr dann unter dem festen Konto an. Die Absage ist ein Satz für den Chat, etwa
  „@fremd:example.org ist in Filmarr keiner Person zugeordnet, deshalb geht über den Agenten
  nichts. Ein Admin trägt den Namen im Chat unter Einstellungen → Personen ein.“
- **Filmarr glaubt den Namen, den Hermes schickt.** Wer Hermes überhaupt schreiben darf, regelt
  Hermes selbst (etwa `MATRIX_ALLOWED_USERS`). Eine Person, die Hermes schreiben darf, könnte
  Hermes bitten, einen anderen Namen einzusetzen; der Skill verbietet das, prüfen kann Filmarr
  es nicht.
- Im Verlauf steht bei einer Anfrage und einem Abbruch die Person („Hermes hat für Anna … in
  Seerr angefragt“, Daten `person`, `person_id`).

Ausgeschaltet nimmt Filmarr ein mitgeschicktes `person` an und übergeht es; alles läuft wie in
0.1.0.

## Werkzeuge

| Werkzeug | Zweck | Ändert etwas |
| --- | --- | --- |
| `search_media` | Filme und Serien über Seerr suchen (`query`, wahlweise `kind` und `limit`, bis 20) | nein |
| `request_media` | Film, ganze Serie oder einzelne Staffeln anfragen (`kind`, `tmdb_id`, wahlweise `seasons`) | ja |
| `cancel_request` | eine Anfrage des Seerr-Kontos des Agenten abbrechen (`request_id`), mit erlaubten Eingriffen jede offene | ja |
| `service_status` | ob die verbundenen Dienste erreichbar sind | nein |
| `list_requests` | die Anfragen mit ihrem Stand (`only`: `open`, `problem` oder `all`, wahlweise `query` für einen Titel, `kind`, `limit` bis 50) | nein |
| `get_status` | wo ein Film oder eine Serie steht (`query`, `tmdb_id` oder `title_id`, wahlweise `kind`) | nein (Hermes folgt danach dem Titel) |
| `queue` | was gerade lädt, über Radarr, Sonarr, SABnzbd und qBittorrent (`limit` bis 50) | nein |
| `whats_new` | was in den letzten Tagen in Jellyfin angekommen ist (`days`, Standard 7, bis 60; `kind`, `limit`) | nein |
| `whats_coming` | was bald erscheint (`days`, Standard 14, bis 60; `kind`, `limit`) | nein |
| `search_subtitles` | Bazarr die fehlenden Untertitel eines Films oder einer Serie suchen lassen, wahlweise nur eine Staffel (`season`), eine Folge (`season`, `episode`) oder eine Sprache (`language`); der Titel wie bei `get_status` ([untertitel.md](untertitel.md#hermes)) | ja (lädt Untertitel) |

Die Werkzeuge zum Stand lesen Filmarrs eigenen Abgleich ([abgleich.md](abgleich.md)) über die
Abfragen in `core/titles/queries.py` und fragen keinen Dienst nach etwas, das der Abgleich schon
kennt. Nur `whats_coming` fragt Radarr und Sonarr nach ihrem Kalender, den Filmarr nicht hält.
Der Stand ist deshalb so frisch wie der letzte Abgleich (Queue und Downloads etwa alle 30
Sekunden).

Jede Antwort hat einen fertigen Satz in `text`, in der eingestellten Sprache, und daneben die
Felder. Hermes gibt den Satz weiter und nimmt die Felder für den nächsten Schritt. Ein Fehler
ist ebenfalls ein Satz, im Feld `error` einer MCP-Antwort mit `isError`, etwa „Seerr hat nicht
geantwortet wie erwartet: Seerr: not reachable“. Bricht ein Werkzeug unerwartet ab, sagt die
Antwort nur das; die Einzelheiten stehen im Log von Filmarr.

**Der Agent sieht keine Einstellungen und keine Zugangsdaten**, in keiner Antwort: keine
Adressen der Dienste, keine Schlüssel, keine Download-Links.

### Werkzeuge für Eingriffe

Nur mit **„Eingriffe über den Agenten erlauben“** (`hermes.decisions`). Sie laufen über
denselben Kern wie die Seite „Eingriffe“ (`core/problems/actions.py`,
[eingriffe.md](eingriffe.md)), mit `hermes` als Auslöser (`core/hermes/decisions.py`).

| Werkzeug | Zweck | Ändert etwas |
| --- | --- | --- |
| `list_decisions` | die offenen Eingriffe, älteste zuerst (`kind`, `limit` bis 50) | nein |
| `get_decision` | ein Eingriff mit Grund, den Worten des Dienstes und den Möglichkeiten (`decision_id`) | nein |
| `decide_request` | eine wartende Anfrage freigeben oder ablehnen (`decision_id`, `approve`, wahlweise `reason`) | ja |
| `find_releases` | Radarr oder Sonarr jetzt suchen lassen, die Treffer mit `release_id` (`decision_id`, wahlweise `season`, `limit` bis 30) | nein |
| `grab_release` | einen Treffer laden; ein Download des Titels in der Queue wird vorher entfernt und gesperrt (`decision_id`, `release_id`) | ja, entfernt etwas |
| `manual_import` | die Dateien eines fertigen Downloads von Hand importieren (`decision_id`, `preview`) | ja |
| `retry` | eine Möglichkeit, die es noch einmal versucht (`decision_id`, `option`: `retry_import`, `blocklist_search`, `search`, `retry_request`, `search_subtitles`, `check_service`, `test_indexer`) | ja |
| `remove_download` | den Download eines Eingriffs samt Dateien im Download-Programm entfernen (`decision_id`) | ja, entfernt etwas |
| `scan_library` | Jellyfin die Bibliotheken einlesen lassen (wahlweise `decision_id`) | ja |
| `answer_report` | auf ein in Seerr gemeldetes Problem antworten (`decision_id`, `text`) | ja, schreibt nach Seerr |
| `resolve_report` | ein in Seerr gemeldetes Problem als erledigt melden (`decision_id`) | ja, schreibt nach Seerr |
| `put_off_decision` | einen Eingriff zurückstellen (`decision_id`, `hours` 1 bis 720, Standard 24) | ja |
| `pause_downloads` | alle Downloads der Filme und Serien in SABnzbd und qBittorrent anhalten | ja |
| `resume_downloads` | sie wieder fortsetzen | ja |

Jeder Eingriff hat in `list_decisions` und `get_decision` die `decision_id` (die Nummer des
Eingriffs in Filmarr), `kind`, einen fertigen Satz in `text` (Grund, dann was gerade läuft, was
zuletzt nicht ging oder die Möglichkeiten), `since`, `link` (die Karte auf der Seite) und
`options`. Jede Möglichkeit nennt `option`, ihre Worte, das Werkzeug (`tool`) und die
`arguments` dafür; `pick_subtitles` geht nur auf der Seite (`page_only`), `wait` ist
`put_off_decision` mit `hours` 1. `get_decision` legt die Worte des Dienstes (`detail`, auf 200
Zeichen gekürzt, ohne Links mit Schlüssel), `facts` (Dienst, Release, Qualität, Größe,
Staffeln, Pfad, freier Platz …) und den letzten Versuch dazu.

Ein Werkzeug führt nur eine Möglichkeit aus, die der Eingriff gerade anbietet; sonst sagt die
Antwort, welche es gibt. Danach stößt Filmarr den Abgleich der betroffenen Dienste an, wie nach
einem Klick auf der Seite. `pause_downloads` hält nur die Kategorien von Radarr und Sonarr an,
die Filmarr aus den Download-Clients dort liest; Downloads anderer Programme, etwa von AudioARR,
laufen weiter.

### `delete_title`

Nur mit **„Löschen über den Agenten erlauben“** (`hermes.deletions`). Löscht einen Film aus
Radarr oder eine Serie aus Sonarr (`title_id`, `files`), in zwei Aufrufen:

1. Ohne `confirm` löscht er nichts. Die Antwort sagt, was ginge, und gibt einen Code
   (`result: confirm_needed`, `confirm`, `expires_at`, `path`, `file_count`, `size_bytes`):
   „Löschen würde „Drive My Car“ (Film, 2021) aus Radarr entfernen und den Ordner
   /movies/Drive My Car (2021) mit 1 Datei (8,6 GB) von der Platte löschen. Nur wenn die Person
   ausdrücklich ja sagt: delete_title noch einmal mit confirm „…“ (gilt 10 Minuten).“
2. Erst mit dem Code löscht er, und nur, wenn sich seither nichts geändert hat (Ordner, Zahl der
   Dateien, mit Dateien auch die Größe). Ein Code gilt 10 Minuten und einmal.

`files: false` lässt die Dateien liegen; Jellyfin zeigt den Titel dann weiter. Einzelne Folgen
oder Staffeln löscht das Werkzeug nicht. Je Stunde löscht es höchstens 5 Titel, danach lehnt es
ab; auch gleichzeitige Aufrufe kommen nicht darüber. Das Gleiche gibt es auf der Titelseite
([eingriffe.md](eingriffe.md#löschen)).

### `search_media`

Sucht über Seerr in der eingestellten Sprache. Jeder Treffer hat `kind` (`movie` oder `series`),
`tmdb_id`, `title`, `year`, eine kurze Beschreibung und `state` aus dem Stand, den Seerr zum
Treffer liefert:

| `state` | Bedeutung |
| --- | --- |
| `available` | schon in Jellyfin; mit `jellyfin_url`, wenn Jellyfin verbunden ist |
| `partially_available` | Serie, ein Teil der Staffeln ist da |
| `requested` | schon angefragt oder wird geladen |
| `not_requested` | anfragbar |
| `blocklisted` | in Seerr gesperrt |

### `request_media`

- Läuft unter dem **festen Seerr-Konto** aus den Einstellungen und ist **sofort freigegeben**
  (`create_request(NewRequest(..., user_id=<Konto>, approve=True))`).
  Lässt Seerr die Anfrage trotzdem warten, gibt Filmarr sie gleich danach frei. Klappt das
  nicht, sagt der Satz, dass sie in Seerr wartet.
- Ohne `seasons` fragt Seerr bei einer Serie alle fehlenden Staffeln an, mit `seasons` nur
  diese. Staffel 0 sind die Specials.
- **Keine Fehler, sondern normale Antworten** (`result`): `available` (schon da),
  `already_requested` (schon angefragt, mit der offenen Anfrage), `nothing_to_request` (bei
  einer Serie ist jede Staffel da oder angefragt), `requested` (neu angelegt, mit `request_id`).
- Fehler mit klarem Satz: kein Konto gewählt, Seerr nicht verbunden, Konto darf nicht
  anfragen, Kontingent erschöpft, Titel gesperrt.
- Bei `requested`, `already_requested` und `nothing_to_request` **folgt Hermes dem Titel**
  (`followed: true`): Filmarr meldet, was aus ihm wird, auch wenn ihn jemand anderes angefragt
  hat.
- Mit [mehreren Personen](#mehrere-personen) unter dem Seerr-Konto der Person; für eine Person
  mit `request` mit ihren Rechten in Seerr, ohne sofortige Freigabe und ohne Folgen. Hat sie kein
  Seerr-Konto in Filmarr, sagt der Satz das.

### `cancel_request`

- Nur Anfragen des festen Kontos. Anfragen anderer Personen fasst der Agent nicht an; der Satz
  sagt das. Mit [mehreren Personen](#mehrere-personen) nur die eigenen der Person, für einen
  Admin auch die des festen Kontos.
- Mit „Eingriffe über den Agenten erlauben“ jede offene Anfrage, mit mehreren Personen nur für
  einen Admin: Wer über Hermes Anfragen ablehnen darf, darf sie auch abbrechen.
- Abgelehnte Anfragen und Titel, die schon da sind, bleiben, wie sie sind.
- Die Anfrage wird in Seerr gelöscht. Danach schaltet Filmarr in Radarr die Überwachung des
  Films aus (wenn noch keine Datei da ist) beziehungsweise in Sonarr die der angefragten
  Staffeln, die noch nicht da sind. **Nichts wird gelöscht**, auch kein laufender Download: Der
  läuft zu Ende, und der Satz sagt das.

### `service_status`

Aus dem Stand der Verbindungen, den Filmarr alle zwei Minuten prüft, eine ausgefallene seltener,
bis alle 30 Minuten ([verbindungen.md](verbindungen.md)):
je Dienst Art, Name, Stand, Version, Zeit der letzten Prüfung, bei einem Problem die letzte gute
Prüfung und die Meldung. Dazu, welche Dienste nicht eingerichtet sind. Keine Adressen.

### `list_requests`

Die Anfragen aus Seerr, wie Filmarr sie abgleicht, neueste zuerst:

- `open` (Standard): wartet auf Freigabe, oder freigegeben und noch nicht in Jellyfin
  (gescheiterte eingeschlossen).
- `problem`: gescheitert, oder der Titel hängt (Import blockiert, Download fehlgeschlagen oder
  ohne Daten, Warnung in der Queue).
- `all`: auch was angekommen ist oder abgelehnt wurde.

`query` zeigt nur Anfragen, deren Titel oder Originaltitel den Text enthält.

Je Anfrage `request_id` (die Nummer in Seerr), `request_status`, `title_id`, `kind`, `tmdb_id`,
`title`, `year`, `status` (der Stand des Titels in einem Wort, siehe unten), `progress` beim
Laden, `problem`, `seasons`, `requested_by` (der Name der Person, wenn das Seerr-Konto einer
gehört, sonst der aus Seerr), `requested_at`, `by_agent` (unter dem Konto von Hermes
angefragt), mit mehreren Personen `own` (eine Anfrage der Person, die schreibt),
`jellyfin_url` und ein Satz. `total` zählt alle, auch die über `limit`. Für eine Person mit
`request` nur ihre eigenen, und der Satz beginnt mit „Nur die Anfragen von Anna.“

`status` kommt aus der Spur des Titels ([abgleich.md](abgleich.md)): `requested`, `declined`,
`approved`, `wanted`, `unmonitored`, `upcoming`, `downloading`, `importing`, `imported`,
`partial`, `available`, `complete`, `removed`.

### `get_status`

Sucht den Titel unter dem, was Filmarr kennt: erst `title_id`, dann `tmdb_id`, sonst der Name
(`query`, auch der Originaltitel). Passen mehrere, nimmt Filmarr den mit genau diesem Namen;
sonst antwortet es mit `result: several` und der Liste, und Hermes fragt nach. Kennt Filmarr den
Titel nicht, `result: unknown` mit dem Hinweis auf `search_media`.

Gefunden (`result: found`): `title` (mit `status`, `stage`, `progress`, `problem`,
`problem_detail`, `jellyfin_url`), die Schritte von der Anfrage bis Jellyfin (`steps`), bei einer
Serie jede Staffel (`seasons` mit Folgen, Dateien, in Jellyfin, ladend, nächste Ausstrahlung),
die Downloads wie bei `queue` und die Anfragen. Der Satz nennt Stand, fehlende Folgen, bis zu
vier Staffeln, Fortschritt und Restzeit des Downloads und ein Problem.

Danach **folgt Hermes dem Titel** (`followed: true`): Filmarr meldet von selbst, was aus ihm
wird. Bei eingeschalteten Rückmeldungen und einem Titel, der noch nicht da ist, sagt der Satz
das auch („Filmarr meldet sich, sobald es da ist.“).

### `queue`

Was Radarr und Sonarr laden, zusammengefasst je Download (eine Staffel in einem Paket ist ein
Eintrag), dazu Downloads in SABnzbd und qBittorrent, die keine Queue nennt. Je Eintrag Titel,
Staffeln und Folgen, Release, Qualität, `state`, `progress`, Größe, Rest, Geschwindigkeit,
`eta_seconds`, Client und Protokoll; bei `stalled`, `import_blocked` und `failed` die Meldung
(`problem_detail`, gekürzt auf 200 Zeichen). Reihenfolge nach `state`:

| `state` | Bedeutung |
| --- | --- |
| `downloading` | lädt |
| `stalled` | bekommt keine Daten |
| `importing` | geladen, wird importiert |
| `import_blocked` | geladen, der Import wartet auf einen Menschen |
| `queued` | wartet im Download-Client |
| `paused` | angehalten |
| `delayed` | wartet wegen der Verzögerung von Radarr oder Sonarr |
| `failed` | fehlgeschlagen |

Keine Download-Links, keine Pfade.

### `whats_new`

Aus den Ereignissen `title.available` des Abgleichs: Titel, die in den letzten `days` Tagen in
Jellyfin angekommen sind, neueste zuerst. Bei einer Serie zählt `new_episodes` die neuen Folgen
über alle Meldungen im Zeitraum. Mit `jellyfin_url`.

### `whats_coming`

Die Kalender von Radarr (Filme: `cinema`, `digital`, `physical`) und Sonarr (Folgen, je Serie,
Tag und Staffel zusammengefasst) für die nächsten `days` Tage, nur was dort überwacht wird.
Die Tage stehen in der Zeitzone des Servers. Antwortet einer der beiden nicht, nennt der Satz
das und die Antwort enthält, was der andere geliefert hat; ist keiner verbunden, ist das ein
Fehler mit Satz.

## Verlauf

Jeder ändernde Aufruf steht mit dem Auslöser `hermes` im Verlauf (`GET /api/v1/events?actor=hermes`):

| Ereignis | Wann | `data` |
| --- | --- | --- |
| `action.request_created` | Anfrage in Seerr angelegt | `request_id`, `kind`, `tmdb_id`, `title`, `seasons`, `seerr_user_id` |
| `action.request_approved` | Filmarr hat eine wartende Anfrage gleich freigegeben | wie oben |
| `action.request_cancelled` | Anfrage in Seerr gelöscht | `request_id`, `kind`, `tmdb_id`, `title`, `seasons` |
| `action.monitoring_stopped` | Radarr oder Sonarr sucht nicht mehr | `request_id`, `tmdb_id`, `movie_id` oder `series_id` und `seasons` |
| `action.*` der Eingriffe | eine Möglichkeit eines Eingriffs, wie auf der Seite ([eingriffe.md](eingriffe.md#verlauf)) | wie dort |
| `action.downloads_paused`, `action.downloads_resumed` | Downloads angehalten oder fortgesetzt | `clients` (Zahl je Programm), `count` |
| `action.title_deleted` | Film oder Serie gelöscht | `service`, `item_id`, `files`, `file_count`, `size_bytes`, `path` |

Dazu ohne Änderung an einem Dienst:

| Ereignis | Wann | `data` |
| --- | --- | --- |
| `hermes.follow` | Hermes folgt einem Titel, nach `get_status` oder `request_media` | `kind`, `tmdb_id`, `name`, `reason` (`asked` oder `requested`) |

Die `action.*`-Ereignisse lösen keine Rückmeldung aus: Hermes hat die Antwort schon.

## Rückmeldungen

Filmarr meldet Hermes von selbst, was aus den Titeln wird, denen Hermes folgt. Wie jede
Benachrichtigung geht das von einem Ereignis im Verlauf aus ([benachrichtigungen.md](benachrichtigungen.md));
der Kanal `hermes` (`channels/hermes.py`) fragt bei jedem neuen Ereignis die Rückmeldungen in
`core/hermes/reports/` und schickt, was dabei herauskommt, signiert an die Route in Hermes.
Versuche (bis zu fünf), das Protokoll der Zustellungen und „nur schicken, was noch nicht ankam“
übernimmt der Versand der Benachrichtigungen; im Protokoll steht der Kanal `hermes` mit dem
Empfänger `hermes`.

### Was gemeldet wird

| `kind` | Wann | Ereignis | Beispiel |
| --- | --- | --- | --- |
| `available` | der Film ist in Jellyfin, oder bei einer Serie jede angefragte Staffel vollständig | `title.available` | „Severance“ (Serie, 2022), Staffel 2 ist jetzt vollständig in Jellyfin. https://… |
| `partially_available` | neue Folgen einer Serie sind in Jellyfin, es fehlen noch welche | `title.available` | Neu in Jellyfin: 2 Folgen von „Severance“ (Serie, 2022), Staffel 2. 4 von 10 Folgen sind da. |
| `declined` | die Anfrage wurde in Seerr abgelehnt | `request.declined` | Anna hat die Anfrage für „The Batman Part II“ (Film, 2027) in Seerr abgelehnt. |
| `problem` | der Download ist fehlgeschlagen, oder Seerr konnte die Anfrage nicht an Radarr oder Sonarr geben, oder Filmarr hat einen hängenden Download von selbst ersetzt | `download.failed`, `request.failed`, `problem.healed` | Der Download von „Dune: Part Two“ (Film, 2024) ist fehlgeschlagen: … https://…/titles/7 |
| `service` | ein Dienst ist nicht erreichbar, lässt Filmarr nicht herein oder ist wieder da | `connection.down`, `connection.up` | Sonarr ist nicht erreichbar. |
| `not_found` | Radarr oder Sonarr findet seit einer Weile nichts | `problem.opened` | Für „Fallen Leaves“ (Film, 2023) hat Radarr seit 26 Std. nichts gefunden. Radarr sucht von selbst weiter. https://…/problems#intervention-18 |
| `downloading` | nach `not_found`: doch noch gefunden, es lädt | `release.grabbed` | „Fallen Leaves“ (Film, 2023) wurde doch noch gefunden und wird jetzt geladen. |
| `decision` | ein Eingriff wartet auf eine Entscheidung | `problem.opened` | Radarr importiert „Drive My Car“ (Film, 2021) nicht: … Das braucht eine Entscheidung in Filmarr. https://… |
| `approval` | eine Anfrage wartet auf Freigabe, nur mit „Eingriffe über den Agenten erlauben“ | `problem.opened` | … Möglich: freigeben oder ablehnen. |
| `test` | „Rückmeldung testen“ | – | Filmarr ist mit Hermes verbunden. … |

- Ist **Jellyfin nicht verbunden**, zählt der Import (`title.imported`) als Ankunft: „ist
  geladen und importiert“ beziehungsweise „Neu geladen: …“. Mit Jellyfin meldet Filmarr erst
  die Ankunft dort, nicht den Import davor.
- Welche Staffeln bei einer Serie zählen: die angefragten, sonst die überwachten und die mit
  Dateien.
- `service` geht immer, unabhängig davon, welchen Titeln Hermes folgt: Fällt Radarr aus,
  bewegt sich nichts, wonach Hermes gefragt hat.
- **Eingriffe** (`core/hermes/reports/problems.py`): Ohne „Eingriffe über den Agenten
  erlauben“ kommen `not_found` und `decision` nur für Titel, denen Hermes folgt, und
  `decision` sagt nur, dass in Filmarr etwas zu entscheiden ist, mit dem Link zur Karte. Ein
  fehlgeschlagener Download oder eine nicht übergebene Anfrage kommt dann als `problem`, ein
  ausgefallener Dienst als `service`, nicht noch einmal als `decision`. Mit dem Schalter kommt
  jeder Eingriff, mit den Möglichkeiten im Satz und in `decision.options`, dazu `approval` für
  jede wartende Anfrage und Dienstprobleme ohne Titel (Platte voll, Indexer gesperrt).
- **Hängender Download ersetzt** (`problem.healed`, [eingriffe.md](eingriffe.md#hängende-downloads-selbst-ersetzen)):
  kommt als `problem` mit `problem: "download_stuck"`, für Titel, denen Hermes folgt, und mit
  „Eingriffe über den Agenten erlauben“ für jeden. Der Satz sagt, was Filmarr getan hat; Hermes
  muss nichts tun.
- Ein Eingriff, der vor dem Versand schon entschieden, zurückgestellt oder erledigt war, wird
  nicht mehr gemeldet. `downloading` kommt nur für den ersten Grab nach einem `not_found`.

### Wem Hermes folgt

Gemeldet wird nur, was Hermes betrifft (`core/hermes/follow.py`):

- jeder Titel mit einer Anfrage des Seerr-Kontos von Hermes (was er selbst angefragt hat),
- jeder Titel, nach dem Hermes mit `get_status` gefragt hat oder den er mit `request_media`
  anfragen wollte, auch wenn ihn jemand anderes angefragt hat (Ereignis `hermes.follow`; kennt
  Filmarr den Titel noch nicht, findet es ihn später über Art und TMDB-ID),
- mit **„Alle Anfragen melden“** jeder Titel, den jemand in Seerr angefragt hat.

Rückmeldungen gehen an eine einzige Route von Hermes, nicht an jede Person einzeln
([Mehrere Personen](#mehrere-personen)).

### Form

`POST` an die Adresse der Route, JSON, UTF-8, mit den Köpfen

- `X-Webhook-Timestamp`: Unix-Zeit in Sekunden. Hermes nimmt nur an, was höchstens fünf
  Minuten von seiner Uhr abweicht.
- `X-Webhook-Signature-V2`: HMAC-SHA256 (hex) von `<timestamp>.<body>` mit dem Secret der
  Route („generic V2“ in Hermes).
- `X-Request-ID`: `filmarr-event-<id>`, gleich bei jedem Versuch derselben Meldung.

```json
{
  "source": "filmarr",
  "event_type": "request.available",
  "kind": "available",
  "text": "„Severance“ (Serie, 2022), Staffel 2 ist jetzt vollständig in Jellyfin. https://jellyfin.example.org/web/#/details?id=…",
  "language": "de",
  "occurred_at": "2026-12-10T12:13:00+00:00",
  "title": {"title_id": 11, "kind": "series", "name": "Severance", "year": 2022, "tmdb_id": 95396, "tvdb_id": 371980, "status": "complete"},
  "link": "https://requests.example.com/titles/11",
  "request": {"request_id": 20, "status": "completed", "seasons": [2], "requested_by": "Alex"},
  "jellyfin_url": "https://jellyfin.example.org/web/#/details?id=…",
  "in_jellyfin": true,
  "seasons": [2],
  "new_episodes": 6,
  "new_in_seasons": [2],
  "episodes": 10,
  "episodes_there": 10
}
```

| Feld | Inhalt |
| --- | --- |
| `event_type` | `request.<kind>` für Titel (wie bei AudioARR), `service.down` oder `service.up` für Dienste, `test`. Danach kann eine Route in Hermes mit `events` filtern |
| `kind`, `text`, `language` | Art, fertiger Satz in der Sprache der Antworten, `de` oder `en` |
| `title` | der Titel, wie Filmarr ihn kennt; fehlt bei Diensten und beim Test |
| `link` | die Seite des Titels in Filmarr (bei Diensten die Verbindungen); nur mit der Adresse aus Einstellungen → Allgemein |
| `request` | die Anfrage dazu: Nummer in Seerr, Stand, Staffeln, wer |
| `available`, `partially_available` | `jellyfin_url`, `in_jellyfin` (`false`: nur importiert), bei Serien `seasons` (gezählt), `new_episodes`, `new_in_seasons`, `episodes`, `episodes_there` |
| `declined` | `decided_by` |
| `problem` | `problem` (`download_failed`, `request_failed` oder `download_stuck`), `reason`; bei `download_stuck` stattdessen `hours`, `progress_percent`, `attempt`, `attempts_at_most`, `release` |
| `service` | `service` mit `kind`, `name`, `state`, `problem` |
| `not_found`, `decision`, `approval` | `decision` (wie in `get_decision`, ohne Titel und Satz; `options` nur mit dem Schalter), `decisions_allowed`, `problems_link` |
| `downloading` | `release`, `quality`, `size_bytes` |

Leere Felder fehlen. **Keine Zugangsdaten, keine Einstellungen, keine Download-Links**, auch
nicht im Satz. Das Secret steht in keiner Logzeile (`register_secret`).

## API für die Seite

Alles unter `/api/v1`, nur für Admins.

| Aufruf | Zweck |
| --- | --- |
| `GET /hermes` | `mcp_url` (Adresse für Hermes), `token_set`, alle Werkzeuge mit Name, Titel, Beschreibung, `read_only`, `destructive` (entfernt etwas) und `switch` (`decisions`, `deletions` oder `null`) |
| `POST /hermes/token` | neues Token, 201 mit `{token}`; das alte gilt sofort nicht mehr |
| `DELETE /hermes/token` | Token löschen, 204 |
| `GET /hermes/seerr-accounts` | die Personen von Seerr; `state` `ok`, `no_connection` (Seerr nicht verbunden oder aus) oder `error` (mit `message`) |
| `GET`/`PATCH /settings/hermes` | `enabled`, `seerr_user_id` (ab 1, `null`: keins), `language` (`de`, `en`), `decisions`, `deletions` (beide `false` nach der Installation) |
| `GET`/`PATCH /settings/hermes_reports` | `enabled`, `webhook_url`, `all_requests`; `webhook_secret_set` statt des Secrets |
| `POST /hermes/reports/secret` | neues Secret der Route, 201 mit `{secret}`; nur in dieser Antwort lesbar |
| `POST /hermes/reports/test` | signierte Testnachricht mit den Werten im Rumpf (Änderungen an `hermes_reports`, gespeichert wird nichts); Antwort `ok`, `message`. 422 bei falschen Werten |

## Ein Werkzeug dazustellen

1. Ein Argument-Modell (von `Args` abgeleitet, keine fremden Felder) und einen `ToolSpec` mit
   englischer Beschreibung, in `core/hermes/tools.py` an `TOOLS` oder, für eine Gruppe, in einem
   eigenen Modul wie `status.py` (`STATUS_TOOLS`, in `TOOLS` eingereiht). Ein Werkzeug hinter
   einem Schalter bekommt `switch="decisions"` oder `"deletions"` (dann gehört es in
   `ALL_TOOLS`, wie `DECISION_TOOLS`); eines, das etwas unwiederbringlich entfernt,
   `destructive=True` (bei MCP `destructiveHint`).
2. Eine Methode, die das geprüfte Argument-Modell bekommt und ein `dict` mit `text` zurückgibt,
   in `HermesTools._handlers` unter dem Namen des Werkzeugs eingetragen. `ToolError("Satz")`
   für Fehler, die Hermes weitergeben soll.
3. Die Sätze in `core/hermes/texts.py` auf Deutsch und Englisch.
4. Was etwas ändert: `self._record("action.…", "deutscher Satz", data)`.
5. Für die Seite einen Satz `hermes.tool.<name>` in `frontend/src/lib/i18n/messages/hermes.*.ts`
   (ohne ihn zeigt die Seite den englischen Titel).
6. Tests in `backend/tests/hermes/` und das Werkzeug in [hermes/SKILL.md](hermes/SKILL.md),
   mit neuer Version; beantwortet es eine Frage, die ohne Art gestellt wird („Was lädt
   gerade?“, „Was hängt?“), auch die Tabelle in [hermes/medien/SKILL.md](hermes/medien/SKILL.md).

Dienste holt ein Werkzeug über `self._services()` (die Rolle, etwa `seerr()` oder `radarr()`,
als `async with`). Ist ein Dienst nicht verbunden, wirft das Öffnen `LookupError`; `optional()`
aus `core/hermes/base.py` macht daraus `None`. Was der Abgleich kennt, liest ein Werkzeug über
`core/titles/queries.py`, nicht beim Dienst.

## Eine Rückmeldung dazustellen

Ein Bereich bringt seine Arten selbst mit, ohne den Kanal zu ändern (so kommen mit FP-14
`not_found`, `downloading`, `decision` und `approval`):

1. Ein Modul in `core/hermes/reports/`, etwa `interventions.py`, mit
   `REPORTS = (ReportSpec(("intervention.opened",), build),)`. Es wird von selbst gefunden; ein
   Ereignis, das zwei Module melden wollen, bricht den Start ab.
2. `build(context: ReportContext) -> Report | None` baut die Meldung oder lässt sie aus.
   `context` hat `session`, `event`, `title` (oder `None`), `hermes` und `reports` (die
   Einstellungen), `now`, `say(key, **werte)` für die Sätze, `label()` („„Dune“ (Film,
   2021)“), `link(pfad)` (Adresse in Filmarr oder `None`), `requests()` (die Anfragen des
   Titels, neueste zuerst) und `report(kind, text, **fakten)`, das die gemeinsamen Felder
   dazulegt.
3. `ReportSpec(..., followed_only=False)` für Ereignisse, die Hermes immer bekommt (bei
   Ereignissen ohne Titel nötig). Sonst nur für Titel, denen Hermes folgt.
4. Die Sätze `report.*` in `core/hermes/texts.py`, Deutsch und Englisch; die Art mit Beispiel
   in die Tabelle oben; Tests nach dem Muster von `backend/tests/hermes/test_reports.py`.

`event_type` im Webhook ist `request.<kind>`; wer eine andere Form braucht, ändert
`event_type()` in `core/hermes/reports/__init__.py`.

## Von Claude gewählt

Diese Punkte standen nicht im Auftrag und sind änderbar:

- **Sprache schon in Teil 1:** Die Sätze der Werkzeuge brauchen eine Sprache, deshalb gibt es
  die Einstellung „Sprache der Antworten“ jetzt; Teil 2 nimmt sie auch für die Rückmeldungen.
- **Abbrechen schaltet die Überwachung aus**, statt nur die Anfrage in Seerr zu löschen: Sonst
  sucht Radarr oder Sonarr weiter, und der Film kommt trotzdem. Nichts wird gelöscht und kein
  Download abgebrochen.
- Abbrechen geht nicht mehr, wenn der Titel schon da ist oder die Anfrage abgelehnt wurde.
- Ein Film, der in Seerr als angefragt gilt, wird nicht noch einmal angefragt; die Antwort
  nennt die offene Anfrage.
- Die Suche liefert höchstens 8 Treffer, auf Wunsch bis 20. Die Beschreibung ist auf 300 Zeichen
  gekürzt.
- Die Adresse für Hermes nimmt die Adresse aus Einstellungen → Allgemein, sonst die des Browsers.
- Die Liste der Seerr-Konten zeigt höchstens 500 Personen.
- Token: 32 Zufallsbytes (`secrets.token_urlsafe`), Prüfsumme SHA-256.
- **Das Secret der Route erzeugt Filmarr** (32 Zufallsbytes), zeigt es einmal und speichert es
  verschlüsselt im Abschnitt `hermes_reports`; eintippen lässt es sich nicht. Hermes erzeugt
  bei `hermes webhook subscribe` ohne `--secret` selbst eins; dann müsste es in Filmarr
  eingetippt werden können.
- Die Rückmeldungen haben einen **eigenen Abschnitt** und hängen nicht am Schalter der
  Werkzeuge; sie nehmen die Sprache der Antworten.
- **Folgen ohne Tabelle:** Wem Hermes folgt, steht im Verlauf (`hermes.follow`) und in den
  Anfragen, deshalb keine Migration. `request_media` lässt Hermes auch einem Titel folgen, den
  schon jemand angefragt hat.
- Ohne Jellyfin zählt der Import als Ankunft. `partially_available` nennt, wie viele Folgen der
  angefragten Staffeln da sind.
- `event_type` im Webhook wie bei AudioARR (`request.<kind>`), Dienste als `service.down` und
  `service.up`. `X-Request-ID` ist `filmarr-event-<id>`.
- `get_status` nimmt bei mehreren Treffern den mit genau dem Namen; die Antworten der Dienste
  sind auf 200 Zeichen gekürzt. `whats_coming` rechnet die Tage in der Zeitzone des Servers.
- Ein Satz endet nicht mit zwei Punkten, wenn er mit einer Abkürzung endet („2 Std.“, „15.12.“).
- **Eingriffe:** zwei Schalter in der Hermes-Seite statt einem; die Werkzeuge heißen wie im
  Auftrag, dazu `put_off_decision` (Zurückstellen, auch für die Möglichkeit „1 Stunde warten“).
  Die Nummer eines Eingriffs heißt für Hermes `decision_id`. Die Möglichkeiten nennen Werkzeug
  und Argumente, damit Hermes nichts raten muss. `pick_subtitles` geht nur auf der Seite.
- `approval` und Dienstprobleme ohne Titel nur mit dem Schalter: ohne ihn kann Hermes nichts
  daran tun. `decision` ohne Schalter nur für Titel, denen Hermes folgt.
- **Mehrere Personen** (FP-22): Wer schreibt, kommt als Argument `person` in jedem Werkzeug, weil
  Hermes den Absender an keinen MCP-Server weitergibt. Admins fragen sofort freigegeben an,
  andere mit ihren Rechten in Seerr. Für Personen mit `request` folgt Hermes keinem Titel, weil
  die Rückmeldungen in den Raum des Betreibers gingen. `search_subtitles` dürfen auch sie; es fügt nur
  Untertitel hinzu. Neue Personen dürfen über Hermes nichts, bis ein Admin es einstellt.
- **Löschen über Hermes in zwei Aufrufen** mit einem Code (16 Hex-Zeichen, 10 Minuten, einmal),
  der an Titel und Wahl der Dateien hängt; ändert sich der Titel dazwischen, muss Hermes neu
  fragen. Gelöscht wird nur ganz (Film oder Serie), ohne Sperrliste für den Import.

## Für den Probebetrieb offen

- **Den MCP-Server in Hermes eintragen** (`config.yaml` wie oben, Adresse
  `https://requests.example.com/mcp`) und legt den Skill ab. Erst dann zeigt sich, ob Hermes
  die Werkzeuge findet und wie er die Sätze weitergibt.
- Seerr-Konto wählen und prüfen, ob die Anfragen in Seerr wirklich sofort freigegeben sind
  (Rechte des Kontos und des API-Keys).
- CSRF-Schutz in Seerr aus.
- Der Reverse-Proxy vor `requests.example.com` muss `/mcp` an Filmarr durchreichen, mit dem
  Kopf `Authorization`.
- Ob Hermes mit dem Skill `medien` bei einem Titel ohne Angabe richtig entscheidet und nur bei
  echtem Zweifel nachfragt (Skill).
- **Die Route `filmarr` in Hermes eintragen** (Secret aus Filmarr, siehe oben), den Webhook in
  Filmarr eintragen, „Rückmeldungen senden“ einschalten und „Rückmeldung testen“ schicken.
  Gegen einen echten Hermes lief der Webhook noch nicht, nur gegen einen nachgebauten Empfänger,
  der die Signatur wie `signature: generic` prüft. Ob Filmarr Hermes unter
  `http://<hermes>:8644` erreicht, hängt vom Netz zwischen den beiden ab.
- Ob Hermes bei `deliver_only` mit `mirror_to_session` eine Antwort auf eine Rückmeldung dem
  richtigen Titel zuordnet, zeigt erst der Versuch.
- **Eingriffe und Löschen über Hermes** liefen nur gegen nachgebaute Dienste. Erst wenn die zwei
  Schalter an sind, zeigt sich, ob Hermes Satz und Möglichkeiten zeigt
  und wirklich erst auf eine ausdrückliche Antwort handelt, und ob die Meldungen `decision`
  nicht zu viele werden.
- **Mehrere Personen** liefen nur gegen nachgebaute Dienste und ohne echten Hermes. Offen: ob
  Hermes in jedem Aufruf wirklich die Kennung des Absenders einsetzt (auch im Gruppenraum), ob
  er sie mit `redact_pii` verbirgt (Filmarr erkennt das, ungeprüft), und ob Seerr Anfragen mit
  `X-API-User` den Rechten der Person nach freigibt oder warten lässt.
- Die Werkzeuge zum Stand und die Rückmeldungen liefen nur gegen die Demo-Welt und nachgebaute
  Dienste. Ob die Sätze im Chat gut lesbar sind und ob Hermes zu oft oder zu selten meldet
  (etwa bei Serien, die Folge für Folge ankommen), zeigt der Betrieb.
