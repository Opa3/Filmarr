# Jellyfin

Jellyfin ist das Ende des Weges eines Titels. Filmarr fragt dort nach, was wirklich angekommen
ist, was neu ist, wer gerade schaut und wer was gesehen hat. Ändern kann Filmarr in Jellyfin
nur eines: einen Scan anstoßen. Es legt nichts an, löscht nichts und fasst keine Dateien an.

Code: `backend/src/filmarr/integrations/mediaserver/` (`base.py` mit Schnittstelle und
Datentypen, `jellyfin.py` mit dem Adapter). Tests und nachgebaute Antworten:
`backend/tests/integrations/mediaserver/`.

Dieses Paket enthält nur den Adapter. Tabellen, Routen und Seiten, die ihn benutzen, kommen
mit dem Abgleich (FP-11) und den Überblick-Seiten (FP-12).

## Verbindung

Eingetragen wird Jellyfin wie jeder andere Dienst unter Einstellungen → Verbindungen
([verbindungen.md](verbindungen.md)).

| Feld | Was hinein gehört |
| --- | --- |
| Adresse | Wie Filmarr Jellyfin erreicht, zum Beispiel `http://jellyfin:8096`. Liegt Jellyfin unter einem Unterpfad, gehört er dazu (`https://medien.example.org/jellyfin`). |
| Öffentliche Adresse | Wie ein Mensch Jellyfin im Browser öffnet. Daraus entstehen die Links auf Titel. Fehlt sie, nimmt Filmarr die Adresse. |
| API-Key | Ein Schlüssel aus dem Dashboard von Jellyfin, siehe unten. |

**API-Key anlegen:** In Jellyfin im Dashboard bei den erweiterten Einstellungen „API-Schlüssel“
öffnen, einen neuen Schlüssel anlegen und ihn „Filmarr“ nennen. Der Schlüssel gehört zu keinem
Konto und darf alles, was ein Admin darf. Wie sich Menschen bei Jellyfin anmelden (etwa über
LDAP), spielt dafür keine Rolle.

Zwei Dinge, die schiefgehen können:

- **Kein Schlüssel aus dem Dashboard, sondern das Zugriffstoken eines Kontos.** Die Prüfung
  der Verbindung kann damit grün sein, die Konten, die laufenden Wiedergaben und die
  Bibliotheken bleiben aber gesperrt (HTTP 403).
- **Ein Proxy mit eigener Anmeldung vor Jellyfin.** Dann bekommt Filmarr die Anmeldeseite statt
  einer Antwort. Als Adresse die interne nehmen, an der Jellyfin selbst antwortet. Filmarr
  folgt keinen Umleitungen und meldet sie als Fehler (`the address redirects (HTTP 302)`).

Der Schlüssel reist in der Kopfzeile `Authorization: MediaBrowser Token="…"` und steht nie in
einer Adresse. Die älteren Wege (`X-Emby-Token`, `api_key` in der Adresse) benutzt Filmarr
nicht; Jellyfin kann sie mit `EnableLegacyAuthorization` ohnehin abschalten.

## Für welche Version

Der Adapter ist gegen die stabile API-Beschreibung (OpenAPI) von Jellyfin gebaut, Stand
Dezember 2026, Version 12.4.0. Er benutzt nur Aufrufe, die es nach unserem Wissen seit
Jellyfin 10.9 gibt. An einem echten Server ist bisher nichts davon gelaufen, weder an einem
aktuellen noch an einem älteren (siehe [unten](#für-den-probebetrieb-offen)). Jellyfin 10.8
und älter sind nicht vorgesehen: Dort braucht nach unserem Wissen ein Teil der Aufrufe ein
Konto statt eines API-Keys.

## Was der Adapter kann

Alle Methoden stehen mit ihren Datentypen in `mediaserver/base.py` (`MediaServer`). Der Kern
benutzt nur diese Schnittstelle.

| Methode | Aufruf bei Jellyfin | Ergebnis |
| --- | --- | --- |
| `status()` | `GET /System/Info` | Version, Name und Kennung des Servers. Bei Fehlern `ok=False` mit Meldung, nie eine Ausnahme. |
| `list_libraries()` | `GET /Library/VirtualFolders` | Bibliotheken mit Art (`movies`, `tvshows`, `mixed`, …) und Ordnern. |
| `list_items(kind, start=, limit=, library_id=, sizes=)` | `GET /Items` | Eine Seite aller Filme, Serien oder Folgen, ältester Zugang zuerst. Mit `sizes` auch die Größe der Dateien (`fields=…,MediaSources`, alle Versionen zusammen), ebenso bei `list_episodes`. |
| `list_episodes(series_id)` | `GET /Shows/{id}/Episodes` | Alle vorhandenen Folgen einer Serie in der Reihenfolge der Serie. |
| `get_item(item_id)` | `GET /Items?ids=` | Ein Eintrag über seine Kennung in Jellyfin, sonst `None`. |
| `find_titles(kind, names, tmdb_id=, tvdb_id=, imdb_id=)` | `GET /Items?searchTerm=` | Film oder Serie über die Kennung bei TMDB, TVDB oder IMDb. |
| `recently_added(limit=)` | `GET /Items`, neueste zuerst | Die zuletzt angekommenen Filme und Folgen. |
| `list_sessions()` | `GET /Sessions` | Wer gerade was auf welchem Gerät schaut. |
| `list_users()` | `GET /Users` | Konten mit letzter Anmeldung und letzter Aktivität. |
| `watch_state(user_id, item_id)` | `GET /Items?ids=&userId=` | Was ein Konto von einem Film, einer Serie oder einer Folge gesehen hat. |
| `list_watched(user_id, start=, limit=)` | `GET /Items?userId=&isPlayed=true` | Eine Seite aller Filme und Folgen, die ein Konto zu Ende gesehen hat. |
| `list_started(user_id, start=, limit=)` | `GET /Items?userId=&filters=IsResumable` | Eine Seite aller Filme und Folgen, die ein Konto angefangen und nicht beendet hat, zuletzt gespielte zuerst. |
| `activity_log(since, start=, limit=)` | `GET /System/ActivityLog/Entries?minDate=&hasUserId=true` | Eine Seite des Aktivitätsprotokolls ab `since`, neueste zuerst: Zeilen mit Konto, Typ, Eintrag und Zeitpunkt. Anfang und Ende einer Wiedergabe sind als `kind` erkannt. |
| `scan(library_id=None)` | `POST /Library/Refresh` oder `POST /Items/{id}/Refresh` | Scan aller Bibliotheken oder einer einzelnen. |
| `scan_state()` | `GET /ScheduledTasks` | Ob der Scan aller Bibliotheken läuft, wie weit er ist, wann und wie der letzte endete. Eine zweite Anfrage an `POST /Library/Refresh` würde einen laufenden Scan abbrechen und neu beginnen. |
| `refresh_item(item_id)` | `POST /Items/{id}/Refresh` | Einen Eintrag neu ansehen, bei einer Serie mit neuen Folgen. |
| `item_url(item_id, server_id=)` | keiner | Link, der den Eintrag in der Oberfläche von Jellyfin öffnet. |
| `parse_webhook(payload)` | keiner | Liest eine Nachricht des Webhook-Plugins. |

Fehler sind die gemeinsamen aus `integrations/base.py`. Dazu kommt `MediaNotFoundError` (eine
`IntegrationResponseError`), wenn Jellyfin eine Serie, eine Bibliothek, ein Konto oder einen
Eintrag nicht kennt. Fehlermeldungen nennen den Namen der Verbindung und den Status, nie eine
Adresse und nie den Schlüssel.

### Was dabei gilt

- **Nur was wirklich da ist.** Jellyfin kann Folgen führen, die es nur aus den Metadaten kennt
  („fehlende Folgen“). Der Adapter lässt sie überall weg.
- **Kennungen gehören zum Eintrag selbst.** Eine Folge trägt die Kennungen der Folge, nicht
  die ihrer Serie. Zur Serie führt `series_id`. Welche Kennungen ein Eintrag hat, hängt davon
  ab, welche Metadaten-Anbieter in der Bibliothek aktiv sind.
- **Seitenweise.** `list_items`, `list_watched`, `list_started` und `activity_log` liefern höchstens 500 Einträge je Aufruf
  (Vorgabe 200). `next_start` der Seite ist der Anfang der nächsten, `None` nach der letzten.
  Ändert sich die Bibliothek während des Lesens, kann ein Eintrag doppelt kommen oder nach
  einer Löschung durchrutschen. Deshalb über die Kennung abgleichen und den Rest dem nächsten
  Lauf überlassen. Am günstigsten liest man eine ganze Bibliothek mit drei Listen: Filme,
  Serien, Folgen. `collect_pages(lambda start: server.list_items(MediaKind.MOVIE,
  start=start))` holt alle Seiten einer Liste.
- **Ein Titel über TMDB, TVDB oder IMDb.** Jellyfin lässt sich nicht nach einer fremden
  Kennung fragen. `find_titles` sucht deshalb nach den Namen, die es bekommt (Titel,
  Originaltitel, …), einen nach dem anderen, und gibt die Treffer zurück, deren Kennung passt.
  Meist ist das einer, zwei, wenn der Titel doppelt vorhanden ist. Ein leeres Ergebnis beweist
  nicht, dass der Titel fehlt: Jellyfin kann ihn unter einem anderen Namen führen, und je Name
  werden höchstens 100 Treffer verglichen. Die vollständige Antwort gibt `list_items`.
- **Ein API-Key ist kein Konto.** Ohne Konto antwortet Jellyfin für alle Bibliotheken und ohne
  Gesehen-Stand. Der Gesehen-Stand kommt aus denselben Listen mit der Kennung des Kontos.
- **Gesehen-Stand einer Serie.** `episodes_total` und `episodes_unplayed` zählen die
  vorhandenen Folgen samt Specials. `last_played_at` ist der Zeitpunkt der zuletzt gesehenen
  Folge, dafür stellt der Adapter eine zweite Frage. Eine Serie ohne eine einzige Folge gilt
  als nicht gesehen, auch wenn Jellyfin selbst sie „gesehen“ nennt.
- **Direkt oder umgewandelt.** `PlaybackSession.method` folgt dem Dashboard von Jellyfin:
  `DirectPlay` (Datei unverändert), `Remux` (Bild und Ton nur umgepackt), `DirectStream` (Bild
  kopiert, Ton umgewandelt), `Transcode` (Bild umgewandelt, das belastet den Server).
- **Aktivitätsprotokoll.** Es hält fest, wer wann eine Wiedergabe begann und beendete, ohne
  Gerät und Position. Jede Zeile hat eine fortlaufende Nummer (`id`); wer weiterliest, vergleicht
  über sie, denn mehrere Zeilen können dieselbe Sekunde tragen. Zeilen ohne Konto (Aufgaben des
  Servers) lässt Jellyfin wegen `hasUserId=true` selbst weg. Wie die Wiedergaben daraus entstehen, steht in
  [wiedergaben.md](wiedergaben.md).
- **Zeiten** sind UTC. Was Jellyfin als „nie“ schreibt (Jahr 1), ist `None`.
- **Scan.** `scan` und `refresh_item` kehren zurück, sobald Jellyfin den Auftrag angenommen
  hat. Der Scan läuft dort im Hintergrund. Gesucht wird nach neuen und geänderten Dateien,
  vorhandene Metadaten werden nicht neu geholt.
- **Links** haben die Form `<öffentliche Adresse>/web/#/details?id=…&serverId=…`.

## Ereignisse über das Webhook-Plugin

Jellyfin meldet von selbst nichts. Mit dem Plugin „Webhook“ aus dem Katalog von Jellyfin
schickt es eine Nachricht, sobald etwas hinzugefügt wurde oder eine Wiedergabe beginnt oder
endet. Filmarr muss dann nicht in kurzen Abständen nachfragen.

Filmarr nimmt die Nachrichten unter `<Adresse von Filmarr>/api/hooks/jellyfin` an und prüft den
Absender am Geheimnis der Verbindung ([verbindungen.md](verbindungen.md#webhooks)). Einrichtung:

1. In Jellyfin das Plugin „Webhook“ aus dem Katalog installieren und Jellyfin neu starten.
2. In den Einstellungen des Plugins ein Ziel vom Typ „Generic Destination“ anlegen.
3. Als „Webhook Url“ `<Adresse von Filmarr>/api/hooks/jellyfin` eintragen, zum Beispiel
   `http://filmarr:8586/api/hooks/jellyfin`. Unter „Headers“ einen Eintrag mit dem Schlüssel
   `Authorization` und dem Wert `Bearer <Geheimnis>` anlegen. Das Geheimnis zeigt die Karte von
   Jellyfin unter Einstellungen → Verbindungen (`GET /api/v1/connections/{id}/webhook`).
4. Bei den Ereignissen „Item Added“, „Playback Start“ und „Playback Stop“ ankreuzen, bei den
   Arten „Movies“ und „Episodes“ (und „Series“, wenn neue Serien gemeldet werden sollen).
5. „Send All Properties (ignores template)“ ankreuzen. Dann schickt das Plugin alle Werte als
   JSON, und es ist keine Vorlage zu pflegen.

Was Filmarr aus einer Nachricht liest: das Ereignis, den Eintrag mit Kennungen (bei Folgen mit
Serie, Staffel und Folge), den Zeitpunkt und bei Wiedergaben Konto, Gerät, App, Position und ob
bis zum Ende geschaut wurde. Andere Ereignisse und andere Arten (Musik, Staffeln) ignoriert
`parse_webhook` (`None`). Eine Nachricht, die eines der drei Ereignisse ist, aber nicht sagt,
um welchen Eintrag es geht, ist ein Fehler.

Wer statt „Send All Properties“ eine eigene Vorlage benutzt, muss mindestens
`NotificationType`, `ItemType` und `ItemId` schicken. Groß- und Kleinschreibung der Namen ist
egal, Zahlen und Ja/Nein dürfen als Text kommen. Der Zeitpunkt aus einer Vorlage ist meist
nicht lesbar, dann gilt der Empfang als Zeitpunkt.

## Tests

Kein Test spricht mit einem echten Jellyfin. `tests/integrations/mediaserver/fake_jellyfin.py`
spielt den Server: Es filtert, sortiert und blättert `GET /Items` nach den Parametern, die es
bekommt, und merkt sich jede Anfrage. Die Antworten in `fixtures/` sind von Hand nach der
API-Beschreibung gebaut, mit erfundenen Kennungen, Konten und Pfaden. Nichts davon ist an
einem echten Server mitgeschnitten. Tests anderer Pakete können denselben nachgebauten Server
benutzen (`FakeJellyfin` als `httpx.MockTransport`).

## Für den Probebetrieb offen

Alles hier lief nur gegen den nachgebauten Server und muss sich an einem echten Jellyfin zeigen.

**Version und Zugriff**

- Welche Versionen wirklich gehen. „Ab 10.9“ ist unser Wissen aus dem Quelltext, nicht geprüft.
- Ob ein API-Key ohne Konto wirklich alle Bibliotheken sieht, auch versteckte, und ob er mit
  der Kennung eines Kontos dessen Gesehen-Stand lesen darf.
- Ob die Konten aus LDAP in `GET /Users` so erscheinen wie lokale.
- Was Jellyfin auf ein unbekanntes Konto antwortet. Der Adapter erkennt beide bekannten
  Antworten (HTTP 404 oder eine Antwort ohne Gesehen-Stand) als „Konto nicht gefunden“.
- Was Jellyfin auf eine unbekannte Bibliothek antwortet. Vermutlich HTTP 400, das erscheint
  dann als allgemeiner Fehler und nicht als „Bibliothek nicht gefunden“.

**Bestand**

- Sammlungen: Jellyfin 12 zeigt einer Liste ohne Konto statt der Filme die Sammlung. Filmarr
  schickt deshalb bei jeder Liste `collapseBoxSetItems=false`. Geprüft an einem leeren Jellyfin
  12.4 mit erfundenen Filmen, noch nicht an einem echten Bestand.
- Welche Kennungen die Einträge bei einer echten Installation tragen (TMDB bei Serien, TVDB nur mit dem Plugin).
  Davon hängt ab, worüber der Abgleich Serien wiederfindet.
- Ob wirklich keine „fehlenden Folgen“ durchkommen, wenn das TMDB-Plugin sie anlegt.
- Wie lange das Lesen der ganzen Bibliothek dauert (200 je Seite) und ob die Seitengröße
  passt.
- Was „hinzugefügt am“ bei einem echten Server bedeutet. Jellyfin kann dafür den Zeitpunkt des Scans oder das
  Datum der Datei nehmen. Davon hängen „zuletzt hinzugefügt“ und die Reihenfolge der Seiten
  ab.
- Wie gut die Suche von Jellyfin deutsche Titel, Originaltitel und Titel mit Satzzeichen
  findet. Davon hängt ab, wie oft `find_titles` trifft.
- Ob die Links einen Titel öffnen, auch von außen über die öffentliche Adresse.

**Wiedergaben und Gesehen-Stand**

- Ob die Einstufung „direkt, umgepackt, umgewandelt“ mit dem Dashboard übereinstimmt.
- Ob die Zahlen einer Serie stimmen (Specials zählen mit) und ob „zuletzt gesehen“ der
  Zeitpunkt der letzten Folge ist.
- Ob von Hand als gesehen markierte Titel in `list_watched` an der richtigen Stelle stehen.
- Die Typen der Zeilen im Aktivitätsprotokoll (`VideoPlayback`, `VideoPlaybackStopped`), ob
  ein API-Key es lesen darf und wie lange Jellyfin es behält.
- Ob `filters=IsResumable` alle angefangenen Filme und Folgen eines Kontos liefert.

**Scan**

- Ob `scan` und `refresh_item` neue Dateien und neue Folgen finden, wie es „Nach neuen und
  geänderten Dateien suchen“ im Dashboard tut, und wie lange das dauert.

**Webhook-Plugin**

- Die Namen und Formen der Werte, die das Plugin schickt. Sie stammen aus unserer Kenntnis des
  Plugins, nicht aus einer mitgeschnittenen Nachricht. Vor allem: Kennungen mit oder ohne
  Bindestriche, `SeriesId` (nur in neueren Versionen des Plugins) und `PlayedToCompletion`.
- Wie schnell „Item Added“ nach einem Import kommt und wie viele Nachrichten eine ganze
  Staffel auslöst.
