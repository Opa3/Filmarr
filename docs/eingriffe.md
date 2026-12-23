# Eingriffe

Filmarr erkennt von selbst, was ohne einen Menschen nicht weitergeht, sagt den Grund in einem
Satz und bietet die Möglichkeiten an, die der Dienst dafür hat (FP-14). Ein Eingriff erledigt
sich von selbst, sobald die Ursache weg ist. Entscheiden kann ein Admin auf der Seite „Eingriffe“
oder im Chat mit Hermes; jede Entscheidung steht danach mit ihrem Auslöser im Verlauf.

Code: `backend/src/filmarr/core/problems/` (`detect.py` erkennt, `store.py` hält die Zeilen und
ihre Zustände, `actions.py` führt die Möglichkeiten aus, `bulk.py` wendet eine Antwort auf
mehrere Karten an, `options.py` sagt, welche es je Anlass gibt, `texts.py` baut den Satz), Aufgaben `jobs/handlers/problems.py`, API
`api/v1/problems.py`, Tabelle `problems` (`db/models/problems.py`, Migration `0007`),
Einstellungs-Abschnitt `problems`, Benachrichtigungen `core/notifications/events/problems.py`.
Freigeben und Ablehnen einer Anfrage liegt in `core/requests/decide.py` und ist dasselbe wie auf
der Seite „Anfragen“. Hermes entscheidet über `core/hermes/decisions.py` und meldet über
`core/hermes/reports/problems.py` ([Über Hermes](#über-hermes)); Löschen liegt in
`core/problems/deletion.py` und `api/v1/deletions.py` ([Löschen](#löschen)), Downloads anhalten
in `core/problems/downloads.py`. Hängende Downloads ersetzt Filmarr auf Wunsch von selbst
(`core/problems/heal.py`, [unten](#hängende-downloads-selbst-ersetzen)).

## Anlässe

| Anlass (`kind`) | Woran Filmarr es erkennt | Ab wann | Möglichkeiten |
| --- | --- | --- | --- |
| `import_blocked` | Radarr/Sonarr meldet den Download als `importBlocked` | sofort | Importieren, Anderes Release laden, Entfernen; mehr: Erneut versuchen, Sperren und neu suchen |
| `download_failed` | Queue-Eintrag `error`/`failed` oder Download im Client `error` | sofort | Sperren und neu suchen, Anderes Release laden, Entfernen |
| `stalled` | Der Client meldet „keine Daten“ (`stalled`), oder der Rest des Downloads ändert sich nicht | Einstellung „steht seit“ (60 Min.) | Eine Stunde warten, Anderes Release laden, Entfernen; mehr: Sperren und neu suchen |
| `not_found` | Titel `wanted`, Anfrage freigegeben, seitdem nichts geladen. Ein Film zählt erst, wenn Radarr ihn sucht (`isAvailable`, nach seiner Mindestverfügbarkeit), die Zeit läuft ab dann. Bei einer Serie, die schon etwas hat (`partial`): eine angefragte Staffel mit ausgestrahlten Folgen, aber ohne eine einzige Datei; „Erneut suchen“ sucht dann nur diese Staffeln | Einstellung „nichts gefunden nach“ (24 Std.) | Erneut suchen, Treffer ansehen und trotzdem laden |
| `approval` | Anfrage in Seerr wartet | sofort | Freigeben, Ablehnen (mit Grund) |
| `request_failed` | Seerr konnte die Anfrage nicht weitergeben | sofort | Erneut weitergeben |
| `not_in_jellyfin` | Titel `imported`, aber nicht in Jellyfin. Serie, die Jellyfin kennt: es zeigt weniger Folgen, als Sonarr Dateien hat (ohne Specials) | Einstellung „nicht in Jellyfin nach“ (30 Min.) | Bibliothek scannen |
| `subtitles_missing` | Bazarr vermisst Untertitel; **ein** Eingriff für alle Titel zusammen (Zahl und Sprachen), ohne Titel | Einstellung „Untertitel fehlen seit“ (48 Std., 0: nie) | Keine eigenen; der Link führt zur Seite „Untertitel“, dort je Titel suchen oder wählen |
| `report` | In Seerr ist eine Problemmeldung zu einem Film oder einer Serie offen (Bild, Ton, Untertitel, Sonstiges) | sofort, ohne Webhook nach höchstens 10 Minuten | Bei einem Film mit Datei oder einer einzelnen Folge: Löschen und neu suchen, Anderes Release ansehen und laden, Als erledigt melden; mehr: Antworten. Ohne Datei oder bei einer ganzen Staffel oder Serie: Anderes Release ansehen und laden, Als erledigt melden, Antworten; mehr: Neu suchen. Bei Untertiteln stattdessen: Untertitel neu suchen, Selbst wählen (nur Film), Als erledigt melden; mehr: Antworten |
| `service` | Verbindung `down`/`auth_failed`; Health-Meldung (Warnung, Fehler) von Radarr, Sonarr, Prowlarr, Bazarr; Wurzelordner mit weniger freiem Platz als eingestellt (50 GB); Indexer von Prowlarr gesperrt | sofort | Verbindung: Erneut prüfen; Indexer: Erneut testen; sonst nur der Hinweis |

Eine Problemmeldung aus Seerr („Problem melden“) steht mit dem Text der Meldung und der letzten
Antwort auf der Karte und erledigt sich, sobald sie in Seerr erledigt ist. „Antworten“ und „Als
erledigt melden“ schreiben nach Seerr; die Karte bleibt nach einer Antwort offen. Ist die Datei
selbst kaputt, gibt es zwei Wege: „Löschen und neu suchen“ ([unten](#löschen-und-neu-suchen))
oder „Treffer ansehen“, also ein anderes Release selbst wählen. Kommt der Import dann
nicht von selbst zustande, steht dort, welche Datei er ersetzen würde. Bei einer ganzen Serie
ohne Staffel gibt es keine Treffer zu wählen (die Suche läuft je Staffel). Hermes zeigt die
Meldungen und kann sie mit dem Schalter für Eingriffe auch beantworten (`answer_report`) und
erledigen (`resolve_report`); Dateien löscht er dafür nicht.

Bei Serien, die Jellyfin nur zum Teil zeigt, zählen allein Staffeln, für die Filmarr einen
Import mitbekommen hat, und nur, wenn Jellyfin auch insgesamt weniger Folgen hat als Sonarr
Dateien: Eine Serie, die Jellyfin bloß anders nummeriert, bleibt ohne Eingriff. Die Zeit läuft,
sobald die Lücke auffällt.

Fehlende Untertitel sind bewusst ein Eingriff: Je Titel wären es bei einer Mediathek mit
Lücken hunderte Karten und Meldungen, unter denen echte Fehler untergehen. Die Meldung kommt
einmal; „Übergehen“ gilt für die Titel, denen dann etwas fehlt. Kommt ein weiterer dazu, fragt
Filmarr neu.

Ein Download, den Radarr oder Sonarr keinem Titel zuordnen kann, ist ein Eingriff ohne Titel.
Er bietet nur, was ohne Titel geht (Entfernen, Erneut versuchen, Sperren und neu suchen).

Die ersten drei Möglichkeiten zeigt eine Seite als Knöpfe, der Rest steht hinter „Mehr“
(`options` der API, in dieser Reihenfolge, `primary` = 3). Zurückstellen und Übergehen gehen bei
jedem Eingriff und zählen nicht als Möglichkeit.

## Zustände

| Zustand | Bedeutung |
| --- | --- |
| `watching` | Intern: bemerkt, aber die Zeit des Anlasses ist noch nicht um. Taucht weder in der API noch im Verlauf auf und verschwindet spurlos, wenn die Ursache vorher geht |
| `open` | Wartet auf eine Entscheidung |
| `snoozed` | Zurückgestellt bis `snoozed_until` (höchstens 30 Tage). Ist die Ursache dann noch da, wird er wieder `open` (`problem.reopened`) |
| `resolved` | Erledigt: die Ursache ist weg (mit `closed_at`) |
| `dismissed` | Übergangen: wird nicht mehr gezeigt, solange diese Ursache dauert. Geht sie, bekommt die Zeile still `closed_at`; kommt dieselbe Ursache später wieder, ist es ein neuer Eingriff. Fasst eine Ursache mehrere Dinge zusammen (Titel ohne Untertitel, nicht gefundene Staffeln) und kommt eines dazu, wird die Zeile still geschlossen und es gibt einen neuen Eingriff |

Jede Ursache hat einen Schlüssel (`key`), etwa `import_blocked:<verbindung>:<download_id>`,
`not_found:<titel>`, `approval:<anfrage>`, `service:connection:<verbindung>`,
`service:health:<dienst>:<verbindung>:disk:<pfad>`, `report:<verbindung>:<meldung>`. Unter den nicht geschlossenen Zeilen ist er
eindeutig; die erledigten bleiben als Verlauf stehen.

## Erkennen

- **`problems.detect`** liest nur Filmarrs Abschrift (Queue, Downloads, Anfragen, Titel,
  Untertitel, Stand der Verbindungen) und fragt keinen Dienst. Läuft nach jedem Abgleich und
  alle 5 Minuten.
- **`problems.services`** fragt Radarr, Sonarr, Prowlarr und Bazarr, was Filmarr nicht spiegelt:
  Health-Meldungen, freien Platz der Wurzelordner, gesperrte Indexer. Alle 10 Minuten. Gelesen
  wird mit `core/system/readings.py`; derselbe Lauf liest auch den freien Platz von SABnzbd und
  qBittorrent und hebt alles für die Systemseite auf ([betrieb.md](betrieb.md#meldungen-der-dienste-und-speicherplatz)).
- **`problems.reports`** liest die offenen Problemmeldungen aus Seerr (`core/problems/reports.py`;
  Filmarr speichert keine Abschrift). Alle 10 Minuten und sofort, wenn Seerrs Webhook eine
  Meldung, Antwort oder Erledigung ansagt.

Ein Lauf schließt nur, was er angesehen hat: Ist Radarr gerade nicht erreichbar, bleiben seine
Health-Meldungen offen, bis er wieder antwortet. Fällt eine Verbindung ganz weg, gehen auch
ihre Meldungen.

„Steht“ heißt: der Client meldet `stalled` (keine Daten) und die Restgröße ist seit der
eingestellten Zeit gleich, oder die Restgröße eines ladenden Downloads ist seit dieser Zeit
gleich. Bewegt sich etwas, auch nur ein wenig bei einem `stalled`-Download, beginnt die Zeit von
vorn.

## Möglichkeiten

Jede Möglichkeit ruft den Dienst über die Adapter auf und steht danach als `action.*` mit dem
Auslöser im Verlauf (`user:<login>`, `hermes`). Danach schaut der Abgleich gleich auf das, was
sich geändert hat, und die Erkennung auf die Eingriffe. Bis zu 15 Minuten nach einer Möglichkeit
gilt der Eingriff als „wird erledigt“ (`working`); ist die Ursache danach noch da, werden die
Möglichkeiten wieder angeboten. Was schiefging, steht in `action_error`.

| Möglichkeit | Was im Dienst passiert |
| --- | --- |
| `import` (Importieren) | Manueller Import der fertigen Dateien so, wie Radarr/Sonarr sie erkannt haben, trotz ihrer Bedenken. Je Film bzw. je Folge nur die größte Datei (kein Sample); Dateien ohne erkannte Folge bleiben liegen. `GET …/import` zeigt vorher, welche |
| `retry_import` (Erneut versuchen) | `RefreshMonitoredDownloads`: der Dienst sieht seine Downloads neu an |
| `other_release` (Anderes Release laden) | Erst jeden Download des Titels in der Queue entfernen und sein Release sperren (Film: alle Downloads des Films; Serie: der Download dieses Eingriffs), ohne dass der Dienst selbst neu sucht, dann den gewählten Treffer laden. `GET …/releases` nennt in `replaces`, was entfernt wird, damit Seite und Hermes es vorher sagen |
| `blocklist_search` (Sperren und neu suchen) | Download entfernen (auch im Client), Release sperren, der Dienst sucht von selbst ein anderes |
| `remove` (Entfernen) | Download aus Queue und Client entfernen, nichts sperren, nicht suchen |
| `wait` (Eine Stunde warten) | Stellt den Eingriff eine Stunde zurück |
| `search` (Erneut suchen) | Radarr: Suche nach dem Film; Sonarr: je Staffel des Eingriffs, ohne Staffeln die ganze Serie |
| `replace_file` (Löschen und neu suchen) | Die Datei löschen, das Release, aus dem sie stammt, sperren, nach einem anderen suchen ([unten](#löschen-und-neu-suchen)) |
| `pick_release` (Treffer ansehen) | Wie „Anderes Release laden“, aus der interaktiven Suche, abgelehnte Treffer mit Grund |
| `approve`, `decline`, `retry_request` | Wie auf der Seite „Anfragen“ (`core/requests/decide.py`) |
| `scan_library` | Jellyfin durchsucht seine Bibliotheken; läuft der Scan schon, läuft er weiter (siehe „Fortschritt eines Scans“) |
| `search_subtitles` | Bazarr sucht die fehlenden Untertitel des Films oder der Serie |
| `pick_subtitles` | Ein Treffer der Untertitel-Anbieter (`GET …/subtitles`) wird geladen |
| `check_service` | Die Verbindung wird sofort geprüft (schreibt selbst `connection.up`/`down`) |
| `test_indexer` | Prowlarr testet den Indexer; bestanden hebt die Sperre auf |

Die beiden Möglichkeiten der Untertitel teilen sich den Kern `core/subtitles/desk.py` mit der
Seite „Untertitel“ ([untertitel.md](untertitel.md)).

Treffer und Untertitel bekommen in Filmarr eine eigene Kennung, 30 Minuten gültig. Die `guid`
eines Releases (bei manchen Indexern ein Link mit Passkey) und der Handle eines Untertitels
verlassen den Server nie, auch nicht im Verlauf.

Schlägt bei „Anderes Release laden“ das Laden fehl, nachdem der alte Download schon entfernt
ist, sagt der Fehler das (`done: "removed"`), und der Verlauf hat `action.download_removed`.

### Löschen und neu suchen

Solange die Datei da ist, bringt eine Suche nichts: Radarr und Sonarr halten sie für gut und
laden kein gleichwertiges Release. `replace_file` (`core/problems/replace.py`) macht deshalb
drei Schritte in dieser Reihenfolge:

1. **Datei löschen.** Hat Radarr oder Sonarr einen Papierkorb eingestellt, landet sie dort.
   Stecken mehrere Folgen in einer Datei, gehen alle.
2. **Release sperren.** Im Verlauf des Dienstes steht, aus welchem Download die Datei kam.
   Dessen Eintrag „geladen“ (`grabbed`) wird als fehlgeschlagen markiert, und der Dienst setzt
   das Release auf seine Sperrliste. Kennt der Verlauf den Download nicht mehr, entfällt das.
3. **Neu suchen**, bei einer Serie genau die Folgen, die in der Datei steckten.

`GET /problems/{id}/replace` sagt vorher, welche Datei geht und welches Release gesperrt wird;
die Seite zeigt das vor dem roten Knopf. `file_id` im Aufruf muss die gezeigte Datei nennen,
sonst geschieht nichts (`changed`). Schlägt nach dem Löschen etwas fehl, sagt der Fehler das
(`done: "file_deleted"`), und der Verlauf hat `action.file_replaced` mit `error`; ein zweiter
Versuch holt nach, was fehlt. Hermes hat diese Möglichkeit nur als Link auf die Seite, und
für mehrere Eingriffe auf einmal gibt es sie nicht.

## Hängende Downloads selbst ersetzen

Einstellungen → Eingriffe → **„Hängende Downloads selbst ersetzen“** (`problems.heal_stalled`,
**aus**, bis ein Admin es einschaltet) mit **„Ersetzen nach (Stunden)“** (`problems.heal_after_hours`,
48, von 1 bis 720). Ist es an, tut `problems.detect` bei einem offenen Eingriff `stalled`, was
ein Admin nach dieser Zeit auch täte: „Sperren und neu suchen“ (`blocklist_search`). Der Download
geht aus Queue und Client, sein Release auf die Sperrliste, Radarr oder Sonarr suchen von selbst
ein anderes. Danach schaut der Abgleich gleich hin, wie nach jeder Möglichkeit.

Im Verlauf stehen zwei Ereignisse: `action.download_removed` wie bei jeder Möglichkeit (Auslöser
`system`, „Filmarr hat den Download … entfernt und gesperrt …“) und `problem.healed` mit dem
Satz, was Filmarr getan hat: „Der Download von „Dune“ (Film, 2021) stand seit 2 Tagen still
(20 % geladen). Filmarr hat ihn entfernt und das Release gesperrt, Radarr sucht ein anderes
(Versuch 1 von 3).“ `problem.healed` benachrichtigt (Gruppe `attention`, wie ein Eingriff, vom
Standard her an, Link zum Titel) und geht als `problem` an Hermes ([Über Hermes](#über-hermes)).
Die Aufgabe `problems.detect` nennt im Ergebnis `healed`, `failed`, wenn sie nichts angesehen
hat, `skipped` (`off`, `no_reading`, `clients`) und `held`: wie viele fällige Eingriffe sie aus
welchem Grund nicht angefasst hat (`person`, `pause`, `stale`, `cap`, `window`), damit ein
Eingriff, der trotz abgelaufener Zeit offen bleibt, sich erklären lässt.

Filmarr handelt nur, wenn es sicher ist:

- Der Eingriff ist offen (nicht zurückgestellt, nicht übergangen), hat einen Titel und steht
  so lange wie eingestellt. Gezählt wird ab dem Beginn des Eingriffs; bewegt sich der
  Download, beginnt die Zeit von vorn ([Erkennen](#erkennen)).
- Über den Eingriff hat keine Person entschieden. Hat jemand „Warten“ gewählt, ihn
  zurückgestellt, übergangen, wieder geöffnet oder Hermes für ihn entschieden, bleibt er bei der
  Person: auch wenn die Zeit abgelaufen ist und die Karte wiederkommt, ersetzt Filmarr nichts,
  das jemand gerade aus der Hand gegeben hat. (Ein Versuch von Filmarr selbst, der fehlschlug,
  gilt nicht als Entscheidung.)
- Die letzte Lesung der Dienste (alle 10 Minuten, [Erkennen](#erkennen)) ist höchstens 30
  Minuten alt und hat keinen Download-Client gefunden, der nicht antwortet oder ohne Netz ist
  (VPN aus, kein Newsserver): dann steht alles um des Clients willen still, nicht wegen des
  Releases. Nach so einem Ausfall beginnt die Zeit von vorn: gezählt wird ab seinem Ende.
- Queue und Download-Client kennen den Download beide und wurden vor höchstens 15 Minuten
  abgeglichen: Filmarr urteilt nicht über eine Abschrift, die nicht mehr stimmt oder die den
  Download-Client gar nicht zeigt.
- An dem Eingriff wurde in der letzten Stunde nichts ausgeführt, auch kein Fehlschlag, den der
  Dienst gemeldet hat.
- Derselbe Titel wurde in den letzten 14 Tagen weniger als dreimal so ersetzt. Danach bleibt der
  Eingriff offen, und ein Admin wählt selbst (etwa „Anderes Release laden“).
- Höchstens fünf Downloads in zehn Minuten, die am längsten stehenden zuerst. Die Aufgabe läuft
  nach jedem Lauf des Abgleichs, also etwa jede Minute; gezählt wird deshalb nach der Zeit
  (die `problem.healed` der letzten zehn Minuten), nicht je Lauf.

Ersetzt wird nur `stalled`. Fehlgeschlagene Downloads, hängende Importe und „nichts gefunden“
bleiben Eingriffe für den Admin. Schlägt es fehl (der Dienst ist weg, der Download schon nicht mehr
in der Queue), steht der Grund wie bei jeder Möglichkeit im Eingriff (`action_error`), und
Filmarr versucht es nicht gleich wieder.

## Seite „Eingriffe“

`/problems`, in der Seitenleiste unter „Betrieb“ ganz oben, mit der Zahl der offenen Eingriffe
daneben. Die Zahl hält sich über die Live-Aktualisierung aktuell (`problem.*`, `action.*`).

- **Eine Karte je Eingriff:** Poster, Titel (ohne Titel: der Dienst), Anlass als Marke, seit
  wann, der Grund in einem Satz, darunter die Worte des Dienstes, wo der Satz sie nicht schon
  enthält. Höchstens drei Möglichkeiten als Knöpfe, deren Aufschrift die Folge sagt
  („Trotzdem importieren“, „Sperren und neu suchen“, „Download entfernen“), der erste
  hervorgehoben. Der Rest steht hinter „…“, dazu „Morgen wieder zeigen“, „In einer Woche wieder
  zeigen“ und „Übergehen, solange es so bleibt“. Ein Eingriff ohne Möglichkeit (Platz knapp,
  Health-Meldung) zeigt nur Zurückstellen und Übergehen.
- **Was vorher gefragt wird:** „Anderes Release wählen“ und „Treffer ansehen“ zeigen die Treffer
  der Suche mit Ablehnungsgrund, zuerst die, die der Dienst nehmen würde, und sagen vorher in
  einem Satz, welcher Download entfernt und gesperrt wird. „Trotzdem importieren“ zeigt die
  Dateien, als was sie importiert werden und welche vorhandene Datei (Qualität, Größe) dabei
  ersetzt wird; dann heißt der Knopf „Vorhandenes ersetzen und importieren“. „Untertitel selbst wählen“ zeigt die Untertitel
  der Anbieter. „Ablehnen“ fragt nach dem Grund. „Download entfernen“ und „Sperren und neu
  suchen“ brauchen einen zweiten Klick, der sagt, welcher Download entfernt und dass seine Daten
  gelöscht werden.
- **Rat der KI:** Ist sie eingeschaltet (Einstellungen → KI), gibt es bei Import blockiert,
  Download fehlgeschlagen, Download steht und nichts gefunden den Knopf „Rat der KI“. Er fragt auf
  Knopfdruck, welche Möglichkeit die KI wählen würde, und zeigt ihren Satz dazu; die Möglichkeit
  bekommt einen Rand. Ausgeführt wird nichts ([ki.md](ki.md#rat-bei-eingriffen)).
- **Filter:** „Nur unbekannte Downloads“ zeigt, was Radarr oder Sonarr keinem Film und keiner
  Serie zuordnen können (ein Download, aber kein Titel; Dienste und Anfragen gehören nicht
  dazu), etwa Downloads einer anderen App. Daneben wählt eine Liste die Art des Anlasses. Beide
  stehen in der Adresse (`?kind=import_blocked&unmatched=1`), gelten in allen drei Ansichten
  und lassen sich mit „Filter aufheben“ zurücknehmen. Die Zahlen daneben zählen die offenen.
- **Mehrere auf einmal:** Jede Karte, über die sich etwas entscheiden lässt, hat links ein
  Kästchen; „Alle sichtbaren auswählen“ setzt alle, „Alle N auswählen“ lädt dazu den Rest der
  Liste nach. Über der Liste erscheint die Leiste der Auswahl mit den Antworten, die für
  mindestens eine ausgewählte Karte gelten (steht eine Zahl dabei, trifft sie nur so viele):
  eine Möglichkeit, die nichts braucht außer dem Klick (siehe [Mehrere auf einmal](#mehrere-auf-einmal)),
  Morgen wieder zeigen, Übergehen, Wieder öffnen. Gearbeitet wird zehn Karten je Anfrage, mit
  „… läuft: 4 von 12“ und „Anhalten“. Jede Karte geht für sich: eine, die sich nicht
  entscheiden lässt, steht danach mit ihrem Grund unter der Leiste und bleibt ausgewählt, die
  anderen gehen durch. „Download entfernen“ und „Sperren und neu suchen“ nennen vorher, wie
  viele und welche Downloads gehen; sind Downloads ohne Titel darunter, hakt die Person
  zusätzlich ab, dass keiner zu einer anderen App gehört, sonst bleibt der Knopf aus.
- **Danach:** „… läuft, die Dienste sind dran“, bis sich der Eingriff erledigt oder 15 Minuten
  vergehen. Ging es nicht durch, sagt die Karte warum, in eigenen Worten je Fehlercode.
- **Ansichten:** Offen, Zurückgestellt, Erledigt (erledigt und übergangen; übergangene lassen
  sich wieder öffnen). „Jetzt prüfen“ startet die Erkennung sofort.
- **Übersicht:** Der Kasten „Eingriff nötig“ mit den drei am längsten wartenden, jeder ein
  Link auf seine Karte; ohne offenen Eingriff fehlt er.
- **Titelseite:** Unter dem Kopf dieselben Karten für den Titel, ohne Poster und Namen. Im
  Verlauf des Titels stehen `problem.*` und `action.*` als eigene Sätze.
- **Einstellungen, Reiter „Eingriffe“:** die fünf Zeiten und Grenzen aus [Erkennen](#erkennen).

- **Titelseite, Kasten „In Radarr“/„In Sonarr“:** „Aus Radarr löschen …“, siehe
  [Löschen](#löschen).

Bilder (Demo-Welt, hell, dunkel, Handy, geöffnete Auswahl): `/mnt/project-files/filmarr/eingriffe/`.

### In der Demo-Welt

Mit `FILMARR_DEMO=1` gibt es Eingriffe der meisten Anlässe: hängende Importe (einer ohne
zugeordneten Film), ein fehlgeschlagener Download, eine fehlgeschlagene und eine wartende
Anfrage, ein Stammordner von Sonarr mit 38 GB frei und ein gesperrter Indexer in Prowlarr. Die
Suche findet für jeden Titel fünf Treffer (zwei passende, zwei abgelehnte, einen gesperrten),
der hängende Import von „The Zone of Interest“ hält Film und Sample
(`backend/src/filmarr/demo/troubles.py`). „Download steht“ und „Untertitel fehlen“ erscheinen
erst nach ihren Zeiten (60 Minuten, 48 Stunden). Entscheiden ändert in der Demo-Welt nichts:
Laden, Importieren, Löschen und Entfernen lehnt sie ab („not part of the demo world“). Nur
die Sperrliste (drei Releases) ändert sich mit „Freigeben“, bis Filmarr neu startet.

## Sperrliste

Die Karte „Sperrliste“ auf der Seite „Aktivität“ zeigt Admins, welche Releases Radarr und
Sonarr nicht mehr laden: Release, Titel, Grund, Dienst, Indexer, Qualität und Zeit, das Neueste
zuerst. Filmarr speichert davon nichts, beide Listen kommen beim Öffnen aus den Diensten
(`core/problems/blocklist.py`), je Dienst höchstens die neuesten 1000 Einträge. Steht dasselbe
Release mehrfach auf der Liste, ist es hier eine Zeile. Antwortet ein Dienst nicht, sagt die
Karte das und zeigt den anderen.

„Freigeben“ nimmt das Release mit allen seinen Einträgen von der Liste. Der Dienst darf es
dann wieder laden, wenn es ihm bei einer Suche begegnet; gesucht wird dabei nicht. Im Verlauf
steht `action.release_unblocked`.

| Aufruf | Zweck |
| --- | --- |
| `GET /api/v1/blocklist` | `items` (`service`, `id`, `release`, `title`, `blocked_at`, `message`, `indexer`, `protocol`, `quality`), `failed` (Dienste, die nicht antworten, mit `code`), `more` (Dienste mit mehr Einträgen, als hier stehen) |
| `DELETE /api/v1/blocklist/{service}/{id}` | Freigeben, 204; 404 `unknown_entry`, 409 `no_connection`, 502 `auth`, `unreachable` |

Beides ist nur für Admins.

## Über Hermes

Mit **„Eingriffe über den Agenten erlauben“** (Einstellungen → Hermes, nach der Installation
aus) entscheidet Hermes wie die Seite, mit `hermes` als Auslöser. Seine Werkzeuge
(`list_decisions`, `get_decision`, `decide_request`, `find_releases`, `grab_release`,
`manual_import`, `retry`, `remove_download`, `scan_library`, `answer_report`,
`resolve_report`, `put_off_decision`, `pause_downloads`, `resume_downloads`) stehen in [hermes.md](hermes.md#werkzeuge-für-eingriffe).
Ausgeschaltet zeigt `/mcp` sie nicht und lehnt sie ab.

- Jeder Eingriff hat für Hermes einen Satz und die Möglichkeiten, jede mit dem Werkzeug und den
  Argumenten dafür. Der Skill sagt Hermes, dass er Satz und Möglichkeiten zeigt und erst
  handelt, wenn die Person ausdrücklich eine gewählt hat.
- Rückmeldungen ([hermes.md](hermes.md#was-gemeldet-wird)): `not_found` (es findet sich nichts),
  `downloading` (doch noch gefunden), `decision` (ein Eingriff wartet), `approval` (eine
  Anfrage wartet auf Freigabe) und `problem` (Filmarr hat einen hängenden Download von selbst
  ersetzt, `problem: "download_stuck"`). Ohne den Schalter nur für Titel, denen Hermes folgt,
  und ohne Möglichkeiten: dann sagt die Meldung, dass in Filmarr zu entscheiden ist, mit dem
  Link zur Karte (`/problems#intervention-<id>`).
- **Downloads anhalten:** `pause_downloads` und `resume_downloads` halten alle Downloads der
  Kategorien von Radarr und Sonarr in SABnzbd und qBittorrent an oder setzen sie fort
  (`pause_all`/`resume_all` der Adapter); Downloads anderer Kategorien laufen weiter. Im
  Verlauf `action.downloads_paused` und `action.downloads_resumed`, ohne Titel.

## Fortschritt eines Scans

„Jellyfin scannen lassen“ startet Jellyfins Scan aller Bibliotheken. Läuft er schon, startet
Filmarr keinen zweiten: Jellyfin würde den laufenden abbrechen und von vorn beginnen.

Jeder Eingriff, für den ein Scan angestoßen wurde, trägt `progress`
(`core/problems/scan.py`, gelesen aus `GET /ScheduledTasks` von Jellyfin):

| `phase` | Bedeutung |
| --- | --- |
| `starting` | Angestoßen, Jellyfin hat noch nicht begonnen |
| `running` | Der Scan läuft, `share` sagt wie weit |
| `reading` | Der Scan ist durch, Filmarr liest nach |
| `over` | Alles vorbei und der Eingriff steht noch: `ok` sagt, ob der Scan durchlief |

Die Seite „Eingriffe“ und die Titelseite zeigen dazu einen Balken und fragen alle paar Sekunden
nach. Die Aufgabe `problems.scan` sieht dem Scan auch ohne offene Seite zu und lässt Filmarr
Jellyfins Bibliothek lesen, sobald er vorbei ist. Sagt Jellyfin nichts über seinen Scan, gilt
wie vorher „die Dienste sind dran“.

## Mehrere auf einmal

`POST /problems/bulk` (`core/problems/bulk.py`) wendet eine Antwort auf bis zu 50 Eingriffe an,
einen nach dem anderen. Jeder geht wie allein gewählt: dieselbe `Actions.run`, derselbe Eintrag
im Verlauf mit dem Login als Auslöser. Was sich nicht entscheiden lässt (inzwischen erledigt,
keine Möglichkeit dieses Eingriffs, der Dienst sagt nein), steht in `failed` mit demselben
Code wie bei einer einzelnen Karte und hält die anderen nicht auf.

| `action` | Bedeutung |
| --- | --- |
| `snooze` (`hours`, sonst 24), `dismiss`, `reopen` | Zurückstellen, Übergehen, Wieder öffnen; ändert nichts in einem Dienst |
| `retry_import`, `search`, `search_subtitles`, `scan_library`, `retry_request`, `approve`, `check_service`, `test_indexer`, `wait` | Die Möglichkeit gleichen Namens |
| `blocklist_search`, `remove` | Wie dort, nehmen aber Downloads samt Dateien weg: nur mit `"confirm": true`, sonst 422 `confirm_required` und nichts geschieht |

Was eine eigene Wahl braucht, geht nicht für viele: `import` (vorher die Dateien ansehen),
`replace_file` (vorher sehen, was gelöscht wird), `other_release`, `pick_release`, `pick_subtitles`, `decline` (Grund) bleiben bei der einzelnen
Karte (422 `invalid`).

## Löschen

Ein Film aus Radarr oder eine Serie aus Sonarr, mit oder ohne Dateien, **nur nach einer
Nachfrage, die sagt, was gelöscht wird** (`core/problems/deletion.py`):

1. **Plan:** Filmarr fragt Radarr oder Sonarr, was der Titel jetzt hat (Ordner, Zahl der
   Dateien, Größe), und gibt einen Code dazu. Gelöscht wird dabei nichts.
2. **Löschen** mit diesem Code. Filmarr fragt noch einmal nach; haben sich Ordner, Zahl der
   Dateien oder (mit Dateien) die Größe geändert, löscht es nicht (`changed`), und der Plan
   muss neu gelesen werden. Ein Code gilt 10 Minuten, nur für denselben Titel und dieselbe Wahl
   zu den Dateien, und nur einmal.

Mit Dateien löscht Radarr oder Sonarr den Ordner des Titels (`deleteFiles=true`); hat der Dienst
einen Papierkorb eingestellt, landen sie dort. Ohne Dateien vergisst der Dienst den Titel nur,
die Dateien bleiben, und Jellyfin zeigt ihn weiter. Im Verlauf steht `action.title_deleted` mit
dem Auslöser, danach gleicht Filmarr Radarr oder Sonarr gleich ab.

- **Auf der Titelseite:** „Aus Radarr löschen …“ im Kasten des Dienstes. Erst die Wahl „Nur aus
  Radarr entfernen“ oder „Mit den Dateien löschen“, dann „Ansehen, was gelöscht wird“ mit dem
  Satz aus dem Plan („Radarr löscht „Drive My Car (2021)“ und den Ordner … samt Dateien (die
  Filmdatei, 8,6 GB).“), dann der rote Knopf. Ist der Code abgelaufen oder hat sich der Titel
  geändert, sagt die Seite das und fragt neu.
- **Über Hermes:** `delete_title`, nur mit dem eigenen Schalter **„Löschen über den Agenten
  erlauben“**, der nach der Installation aus ist und nicht am Schalter für Eingriffe hängt. Der
  erste Aufruf gibt den Satz und den Code, erst ein zweiter mit dem Code löscht
  ([hermes.md](hermes.md#delete_title)).

| Aufruf | Zweck |
| --- | --- |
| `POST /api/v1/deletions/plan` | `{"title_id", "files", "seasons"}` → `name`, `kind`, `year`, `service`, `files`, `path`, `size_bytes`, `file_count`, `seasons`, `confirm`, `expires_at` |
| `POST /api/v1/deletions` | `{"title_id", "files", "seasons", "confirm"}` → `title_id`, `service`, `files`, `seasons` |

`seasons` ist freiwillig und kommt von der Seite „Aufräumen“: nur diese Staffeln einer Serie,
immer mit Dateien; Sonarr überwacht sie nicht mehr und löscht ihre Episodendateien, die Serie
bleibt ([aufraeumen.md](aufraeumen.md#eine-staffel-löschen)). Im Verlauf steht dann
`action.seasons_deleted`.

Fehler als `{"detail": {"code", "message"}}`: 404 `unknown_title`, `not_managed` (Radarr oder
Sonarr haben den Titel nicht), 409 `confirm` (kein gültiger Code), `changed`, `gone`, sonst 502
(`no_connection`, `refused`, `auth`, `unreachable`).

## Verlauf

| Ereignis | Wann | Felder in `data` |
| --- | --- | --- |
| `problem.opened` | Ein Eingriff ist offen; `message` ist der Satz | `problem_id`, `problem` (Anlass), Titel wie bei allen Titel-Ereignissen, `service`, `release`, `quality`, `seasons`, `requested_by`, `languages`, `subject`, `indexer`, `path`, `detail`, `since` |
| `problem.resolved` | Die Ursache ist weg | wie oben, `after` (die Möglichkeit, nach der es erledigt war) |
| `problem.snoozed`, `problem.dismissed`, `problem.reopened` | Zurückgestellt (`until`), übergangen, wieder offen | wie oben |
| `problem.healed` | Filmarr hat einen hängenden Download von selbst entfernt und gesperrt ([oben](#hängende-downloads-selbst-ersetzen)); `message` ist der Satz | `problem_id`, `problem` (`stalled`), Titel, `service`, `release`, `quality`, `seasons`, `reason`, `progress` (Prozent), `hours` (so lange stand er), `tries`, `max_tries`; Auslöser `system` |
| `action.import_started`, `action.import_retried`, `action.release_grabbed` (`replaced`, `rejections`), `action.download_removed` (`releases`, `blocklisted`, `search`), `action.search_started`, `action.library_scanned`, `action.subtitles_searched`, `action.subtitle_downloaded` (`language`, `provider`), `action.indexer_tested` (`ok`, `messages`) | Eine Möglichkeit wurde ausgeführt | `problem_id`, `problem`, Titel, `service` |
| `action.file_replaced` | Datei gelöscht, Release gesperrt, neu gesucht ([oben](#löschen-und-neu-suchen)) | `problem_id`, `problem`, Titel, `service`, `release`, `blocklisted`, `deleted`, `quality`, `size_bytes`, `episodes`, `search`, `error` (nur, wenn nach dem Löschen etwas fehlschlug) |
| `action.release_unblocked` | Ein Release von der [Sperrliste](#sperrliste) genommen | Titel, `service`, `release`, `indexer` |
| `action.title_deleted` | Film oder Serie gelöscht | Titel, `service`, `item_id`, `files`, `file_count`, `size_bytes`, `path` |
| `action.downloads_paused`, `action.downloads_resumed` | Downloads angehalten, fortgesetzt (Hermes) | `clients` (Zahl je Programm), `count` |

Freigeben, Ablehnen und erneut Weitergeben schreiben wie bisher `action.request_*` und
`request.*`. Welche Ereignisse benachrichtigen, steht in
[benachrichtigungen.md](benachrichtigungen.md#ereignisse).

## API

Alles unter `/api/v1/problems`, nur mit Anmeldung. `lang=de|en` wählt die Sprache von `reason`.

| Aufruf | Zweck |
| --- | --- |
| `GET /problems` | Liste; `state` (mehrfach: `open`, `snoozed`, `resolved`, `dismissed`; ohne: offen und zurückgestellt), `kind`, `title_id`, `unmatched` (nur Downloads ohne Titel), `limit`, `offset`. Offene: die am längsten wartenden zuerst |
| `GET /problems/scan` | Der Scan von Jellyfin: `known`, `running`, `share` (0 bis 1), `finished_at`; `known: false`, wenn Jellyfin nichts sagt |
| `GET /problems/summary` | `open`, `snoozed`, `by_kind`, `unmatched` (offene Eingriffe um einen Download ohne Titel): die Zahlen für Seitenleiste, Übersicht und Filter |
| `GET /problems/{id}` | Ein Eingriff mit `reason`, `detail`, `data`, `title`, `options`, `primary`, `advisable`, `working`, `action_error` |
| `POST /problems/{id}/advice` | Rat der KI, 202 mit der Aufgabe ([ki.md](ki.md#rat-bei-eingriffen)) |
| `POST /problems/{id}/snooze` | `{"hours": 3}` oder `{"until": "…"}`, ohne: 24 Stunden |
| `POST /problems/{id}/dismiss`, `…/reopen` | Übergehen, wieder öffnen |
| `GET /problems/{id}/releases` | Interaktive Suche (dauert), mit `replaces`; Serien `season=` |
| `GET /problems/{id}/import` | Die Dateien des Downloads und welche „Importieren“ nimmt |
| `GET /problems/{id}/replace` | Was „Löschen und neu suchen“ täte: `file` (`id`, `name`, `quality`, `size_bytes`, `episodes`), `release`, `blocks` |
| `GET /problems/{id}/subtitles` | Was die Untertitel-Anbieter für den Film haben |
| `POST /problems/{id}/actions/{option}` | Eine Möglichkeit ausführen; Body `release_id`, `subtitle_id`, `reason`, `comment` oder `file_id` |
| `POST /problems/bulk` | Eine Antwort für mehrere Eingriffe: `{"ids": [...], "action": "…", "hours": 6, "confirm": true}`, siehe [Mehrere auf einmal](#mehrere-auf-einmal) |
| `POST /problems/detect` | Jetzt suchen (202) |

Fehler kommen als `{"detail": {"code", "message", "done", "reason"}}`: 404 `unknown_problem`,
422 `invalid` (Treffer oder Staffel fehlt, eine Antwort, die nicht für viele gilt), 422
`confirm_required` (Downloads wegnehmen ohne Bestätigung), 502 `unreachable`, `auth`, `csrf`, sonst 409
(`closed`, `not_offered`, `expired`, `changed`, `not_allowed`, `no_connection`, `gone`,
`nothing_to_import`, `refused` mit den Worten des Dienstes).

## Von Claude gewählt

- Ein interner Zustand `watching`, damit Anlässe mit Wartezeit nicht vorher im Verlauf stehen
  und spurlos gehen, wenn sie sich vorher erledigen.
- „Steht“ misst die Restgröße statt der Geschwindigkeit: eine Momentaufnahme der
  Geschwindigkeit sagt wenig, eine Restgröße, die sich eine Stunde nicht ändert, viel.
- Fehlgeschlagener Download, fehlgeschlagene und wartende Anfrage und eine ausgefallene
  Verbindung benachrichtigen nicht ein zweites Mal als `problem.opened`: das melden schon
  `download.failed`, `request.failed`, `request.created` und `connection.down`.
- 15 Minuten „wird erledigt“ nach einer Möglichkeit; „Eine Stunde warten“ stellt für genau eine
  Stunde zurück; Zurückstellen ohne Angabe 24 Stunden, höchstens 30 Tage.
- „Importieren“ nimmt je Film oder Folge nur die größte Datei, damit kein Sample mitkommt.
- „Anderes Release laden“ entfernt bei Filmen jeden Download des Films in der Queue (ein Film
  hat Platz für einen), bei Serien nur den Download des Eingriffs (andere Folgen laden weiter).
- „Löschen und neu suchen“ ist nie der hervorgehobene Knopf und braucht einen Blick auf die
  Datei. Es gilt für genau eine Datei; für ganze Staffeln und Serien gibt es das nicht.
- Die Sperrliste steht unter „Aktivität“, nicht unter „Eingriffe“: Dort wartet nichts auf eine
  Antwort.
- „Erneut versuchen“ ist das Kommando `RefreshMonitoredDownloads`, dafür hat der Adapter
  `refresh_downloads()` bekommen.
- Health-Meldungen von Prowlarr über ausgefallene Indexer (`IndexerStatusCheck`,
  `IndexerLongTermStatusCheck`) werden übergangen: der gesperrte Indexer ist ein eigener
  Eingriff mit Namen und Grund.
- Die Seite steht unter „Betrieb“ ganz oben (`order` 5), nicht unter der Übersicht, wie die
  Tabelle in [oberflaeche.md](oberflaeche.md) es früher vorsah: so will es der Auftrag.
- Die Zahl in der Seitenleiste zählt nur offene Eingriffe, keine zurückgestellten.
- Der erste Knopf ist hervorgehoben, außer er heißt „Download entfernen“: Entfernen allein ist
  nie das, wofür ein Eingriff da ist.
- Zurückstellen gibt es für einen Tag und eine Woche, nicht frei wählbar.
- Die Demo-Welt lehnt Entscheidungen weiter ab, statt sich zu ändern: Bilder und Tests bleiben
  so jedes Mal gleich.
- Die erste Erkennung nach dem Start öffnet sofort, was schon länger hängt (eine Anfrage, die seit
  zwei Tagen nichts gefunden hat, wartet nicht noch einmal 24 Stunden).
- **Hermes:** zwei getrennte Schalter (Eingriffe, Löschen); das zusätzliche Werkzeug
  `put_off_decision`; `pick_subtitles` nur auf der Seite; die Meldungen `decision` ohne
  Schalter nur für Titel, denen Hermes folgt, und ohne doppelte Meldung neben `problem` und
  `service` (siehe [hermes.md](hermes.md#von-claude-gewählt)).
- **Downloads anhalten** betrifft nur die Kategorien von Radarr und Sonarr, nicht den ganzen
  Client, damit AudioARR und andere Programme weiterladen; gibt es dafür keine Kategorie, fasst
  Filmarr den Client nicht an.
- **Löschen** nur ganz (Film oder Serie), keine einzelnen Folgen oder Staffeln, und ohne
  Sperrliste für den Import (`addImportExclusion`): Ein gelöschter Titel kann später wieder
  angefragt werden. Der Code gilt 10 Minuten und einmal; Abweichungen bei Ordner, Dateizahl oder
  Größe brechen ab.
- Löschen schreibt kein `problem.*`: Offene Eingriffe des Titels erledigen sich mit dem nächsten
  Abgleich von selbst.
- **Hängende Downloads selbst ersetzen:** aus, bis ein Admin es einschaltet; 48 Stunden Standard
  (so lange, dass ein Newsserver oder eine Torrent-Gegenstelle zwischendurch ausfallen kann);
  nur `stalled`, nur „Sperren und neu suchen“ (der Dienst sucht nach seinem Profil, Filmarr
  wählt kein Release); höchstens dreimal je Titel in 14 Tagen, damit ein Titel, für den es
  nichts Gutes gibt, nicht endlos Releases verbraucht; die Sicherungen oben (Lesung der Dienste
  nicht älter als 30 Minuten, kein Download-Client in Not, Abgleich nicht älter als 15 Minuten,
  eine Stunde Ruhe nach jedem Versuch, fünf in zehn Minuten, nichts, worüber eine Person schon
  entschieden hat).
- Die Meldung ist `problem.healed` in der Gruppe `attention` und damit vom Standard her an,
  zusätzlich zu `action.download_removed` (`activity`, vom Standard her aus). Hermes bekommt
  sie als `problem` für Titel, denen es folgt, mit dem Schalter für alle. Der Skill bleibt bei
  1.4.0: die Meldung ist eine Nachricht für die Person, keine Aufgabe für Hermes.
- Nach einem Ausfall eines Download-Clients zählt die Zeit von vorn
  (`LatestReadings.clients_at_fault_at`, im Speicher: nach einem Neustart beginnt Filmarr mit
  der ersten Lesung, die nach wenigen Sekunden kommt).

- Mehrere Karten auf einmal gehen über eine eigene Anfrage, nicht als viele einzelne vom
  Browser: so prüft der Server die Bestätigung (`confirm`) selbst, und jede Antwort nennt je
  Karte, was daraus wurde. Zehn Karten je Anfrage, damit die Seite zeigen kann, wie weit sie
  ist, und sich anhalten lässt; der Server nimmt bis zu 50.
- „Unbekannt“ heißt: ein Download, aber kein Titel (`title_id` leer, `download_id` gesetzt).
  Hörbücher von AudioARR in der Kategorie von Radarr sind ein typisches Beispiel (siehe
  [abgleich.md](abgleich.md)); bei „Download entfernen“ für solche Karten muss die Person
  bestätigen, dass keiner zu einer anderen App gehört, weil die Dateien mit weggehen.
- Nicht für viele: Importieren, Anderes Release, Treffer ansehen, Untertitel selbst wählen,
  Ablehnen. Sie brauchen eine Wahl oder einen Grund je Karte.

## Für den Probebetrieb offen

- Ob `RefreshMonitoredDownloads` bei echten Radarr und Sonarr einen hängenden Import löst, oder
  ob dafür nur der manuelle Import hilft.
- Ob der manuelle Import mit der erkannten Zuordnung bei echten Downloads die richtigen Dateien
  nimmt (Mehrteiler, Extras, Staffelpakete mit Sonderfolgen).
- Ob Sonarr Treffer einer Staffelsuche ohne Zuordnung mit `series_id` annimmt.
- Ob die Zeiten (60 Min. „steht“, 24 Std. „nichts gefunden“, 30 Min. „nicht in Jellyfin“,
  48 Std. „Untertitel fehlen“, 50 GB frei) zu einer echten Bibliothek passen.
- Wie viele Health-Meldungen echte Dienste im Alltag haben, und ob einige davon übergangen
  werden sollten.
- Ob die Aufschriften der Knöpfe ohne Erklärung klar sind, und ob drei Knöpfe je Karte auf dem
  Handy reichen.
- Wie lange die interaktive Suche bei echten Indexern dauert (die Seite wartet ohne Grenze).
- Löschen lief nur gegen nachgebaute Radarr und Sonarr. Ob echte Radarr und Sonarr den Ordner
  mit `deleteFiles=true` ganz entfernen (oder in den Papierkorb legen) und ob Jellyfin den Titel
  danach von selbst vergisst.
- Ob `pause_all`/`resume_all` mit den Kategorien bei echten SABnzbd und qBittorrent genau die
  Downloads von Radarr und Sonarr treffen.
- Hermes mit den zwei Schaltern: erst wenn sie eingeschaltet sind, zeigt sich, ob Hermes wirklich
  nur auf eine ausdrückliche Antwort handelt.
- Das Ersetzen lief nur gegen nachgebaute Radarr, Sonarr, SABnzbd und qBittorrent. Ob bei
  echten Diensten nach dem Sperren wirklich von selbst ein anderes Release kommt, ob 48 Stunden
  und höchstens drei Versuche passen und ob „steht“ bei echten Downloads (Usenet, Torrents ohne
  Gegenstelle) zur richtigen Zeit auslöst.
- Entfernt Filmarr einen Torrent samt Dateien, kann ein Tracker mit Seed-Pflicht das als
  Hit-and-Run zählen. Filmarr kennt keine Seed-Pflicht und behandelt jeden Torrent wie einen
  Usenet-Download. Für die eigenen Tracker prüfen, bevor es dauerhaft an bleibt.
