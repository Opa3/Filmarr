# Untertitel

Die Seite „Untertitel“ (FP-16, Adresse `/subtitles`, unter „Medien“) zeigt, was
Bazarr an Untertiteln vermisst: je Film und Serie die fehlenden Sprachen, seit wann, bei Serien
wie viele Folgen in welchen Staffeln. Von dort lässt Filmarr Bazarr suchen, für eine Staffel,
eine Folge oder nur eine Sprache, oder zeigt die Treffer der Anbieter zum Selbstwählen. Daneben
steht, welche Anbieter liefern, welche gesperrt sind und bis wann, und was in Bazarrs
Warteschlange steht.

Code: `backend/src/filmarr/core/subtitles/` (`desk.py` spricht mit Bazarr und merkt sich
Treffer, `orders.py` führt die Aufträge der Seite aus und schreibt den Verlauf, `queries.py`
liest Filmarrs Abschrift), API `api/v1/subtitles.py`, Aufgabe `jobs/handlers/subtitles.py`,
Ereignis `core/notifications/events/subtitles.py`, Demo `demo/subtitles.py`; Oberfläche
`frontend/src/routes/subtitles/`, `frontend/src/lib/subtitles/`, `frontend/src/lib/api/subtitles.ts`.

Bazarr kennt Titel nur über die Kennungen von Radarr und Sonarr. Deshalb gehen Filme über ihre
ID in Radarr, Serien über ihre ID in Sonarr und Folgen über Sonarrs ID der Folge, so wie Bazarr
sie nennt.

## Woher die Seite es weiß

| Was | Woher | Wie frisch |
| --- | --- | --- |
| Fehlende Untertitel je Film und Serie, seit wann | Filmarrs Abschrift (`subtitle_states`, Quelle `bazarr.subtitles` des Abgleichs, [abgleich.md](abgleich.md)) | alle 15 Minuten, und zwei Minuten nach jedem Auftrag der Seite |
| Folgen einer Serie mit Lücken, vorhandene Untertitel | Bazarr, beim Aufklappen gefragt | live |
| Anbieter, Sperren, Warteschlange | Bazarr, beim Öffnen und nach jedem Auftrag gefragt | live |
| Treffer der Anbieter | Bazarrs manuelle Suche | live, kann bis drei Minuten dauern |

„Seit“ ist der Zeitpunkt, an dem Filmarr die Lücke zum ersten Mal gesehen hat, nicht der, an dem
die Datei kam. Ein offener Eingriff „Untertitel fehlen“ ([eingriffe.md](eingriffe.md)) steht an
der Zeile und führt dorthin.

## Aufträge

| Knopf | Was Bazarr tut |
| --- | --- |
| Fehlende suchen | Film: sucht alle fehlenden Untertitel und lädt die besten. Serie: dasselbe für die ganze Serie |
| Nur Deutsch suchen (Menü „…“) | Sucht nur diese Sprache |
| Staffel 1 suchen | Jede Folge der Staffel, der etwas fehlt, einzeln |
| Suchen (bei einer Folge) | Diese Folge, auch wenn ihr nichts fehlt |
| Selbst wählen | Fragt die Anbieter und zeigt ihre Treffer, die besten zuerst, mit Sprache, Anbieter, wie gut er passt (0 bis 100 %), was nicht passt, für Hörgeschädigte, erzwungen |
| Diesen laden | Lädt den Treffer und legt ihn neben das Video |
| Sperren aufheben | Bazarr fragt alle Anbieter sofort wieder |

Eine Staffel oder eine Serie mit Sprache wird Folge für Folge beauftragt, höchstens 50 auf
einmal; die Seite sagt, wie viele für die nächste Suche übrig bleiben. Bazarr sucht im
Hintergrund. Zwei Minuten nach einem Auftrag liest Filmarr die fehlenden Untertitel neu
(`subtitles.recheck`), die Seite zeigt das von selbst.

Treffer bekommen in Filmarr eine eigene Kennung, 30 Minuten gültig, und gelten nur für den Film
oder die Folge, für die sie gezeigt wurden. Der Handle eines Untertitels bei Bazarr verlässt
den Server nie.

Fehler kommen mit einem Code zurück (`detail.code`), die Seite sagt sie in ihren Worten:

| Code | Bedeutung | HTTP |
| --- | --- | --- |
| `no_connection` | Keine aktive Verbindung zu Bazarr | 409 |
| `invalid` | So lässt es sich nicht suchen (etwa eine ganze Serie selbst wählen) | 422 |
| `expired` | Der Treffer ist abgelaufen oder gehört zu etwas anderem | 409 |
| `gone` | Bazarr kennt den Film, die Serie oder die Folge nicht (mehr) | 409 |
| `nothing_missing` | Der Staffel fehlt nichts mehr | 409 |
| `refused` | Bazarr sagt nein; sein Satz steht in `detail.reason` | 409 |
| `csrf`, `auth` | Bazarr lässt Filmarr nichts ändern oder nicht herein | 502 |
| `unreachable` | Bazarr antwortet nicht | 502 |

## Gemeinsam mit den Eingriffen

Die Möglichkeiten „Erneut suchen“ und „Von Hand wählen“ des Eingriffs „Untertitel fehlen“
(FP-14) und die Seite benutzen denselben Kern: `core/subtitles/desk.py` (`SubtitleDesk`) spricht
mit Bazarr, übersetzt seine Fehler und merkt sich Treffer. Der Eingriff verhält sich wie vorher;
seine Treffer und die der Seite sind getrennt.

Die Seite schreibt dieselben Ereignisse wie die Eingriffe, ohne `problem_id`:

| Ereignis | Wann | Daten |
| --- | --- | --- |
| `action.subtitles_searched` | Bazarr wurde suchen lassen | `service`, `languages`, `language` (wenn nur eine), `season` und `episode` (eine Folge) oder `seasons` und `episodes` (mehrere) |
| `action.subtitle_downloaded` | Ein Treffer wurde geladen | `service`, `language`, `provider`, bei Folgen `season`, `episode` |
| `action.subtitle_providers_reset` | Die Sperren der Anbieter wurden aufgehoben | `service`, `providers` (die gesperrten) |

Die ersten beiden haben einen Titel und stehen in seinem Verlauf; die Benachrichtigung führt wie
bei den Eingriffen nach `/problems`. `action.subtitle_providers_reset` gehört zu keinem Titel und
führt nach `/subtitles`.

## Auf der Titelseite

Fehlt einem Titel etwas, hat seine Seite die Karte „Untertitel“ (`lib/subtitles/TitleSubtitles.svelte`)
mit denselben Angaben und Knöpfen wie eine Zeile der Seite (`GapBody.svelte`): fehlende Sprachen,
seit wann, Folgen je Staffel, offener Eingriff, suchen, nur eine Sprache, selbst wählen, Folgen
zeigen. Fehlt nichts, gibt es die Karte nicht; die Spur zeigt dann den Schritt „Untertitel“ als
erledigt. Läuft der Schritt noch, nennt die Spur jetzt seit wann (seit Bazarr zum ersten Mal
etwas vermisst hat). Die Karte ersetzt die Zeile „Untertitel fehlen: de, en:forced“ der Fakten.

## Hermes

Das Werkzeug `search_subtitles` (`core/hermes/subtitles.py`) läuft über dieselben Aufträge, mit
`hermes` als Auslöser, und braucht keinen Schalter: Suchen ändert an der Bibliothek nichts, es
kommen nur Untertitel dazu. Der Titel wird wie bei `get_status` genannt (`query`, `tmdb_id` oder
`title_id`), dazu wahlweise `season`, `episode` (nur mit `season`) und `language`.

| `result` | Wann |
| --- | --- |
| `searching` | Bazarr sucht; `languages`, bei Folgen `episodes` (`S01E03`) und `left_out` |
| `nothing_missing` | Ohne Sprache und ohne Staffel fehlt laut Filmarrs Abschrift nichts, oder der genannten Staffel fehlt nichts; Bazarr wird nicht gefragt |
| `several`, `unknown` | wie bei `get_status` |

Fehler kommen als Satz (kein Bazarr, Bazarr kennt den Titel nicht, Bazarr lehnt ab, ist nicht
erreichbar). Einen Treffer selbst wählen geht nur auf der Seite: FP-14 bietet `pick_subtitles`
dem Agenten nicht an, so verlassen weder Bazarrs Handles noch die Links der Anbieter den
Server. Im Verlauf steht „Hermes hat Bazarr … suchen lassen“.

## API

| Aufruf | Was |
| --- | --- |
| `GET /api/v1/subtitles` | Filme und Serien mit Lücken (`kind`, `language`, `q`, `sort=since\|name`, `limit`, `offset`), dazu Zahlen, Sprachen und die Verbindung zu Bazarr |
| `GET /api/v1/subtitles/titles/{title_id}` | Was ein Titel vermisst, für seine Seite (`gap` oder `null`) |
| `GET /api/v1/subtitles/series/{id}/episodes` | Die Folgen einer Serie mit Lücken, live |
| `GET /api/v1/subtitles/bazarr` | Anbieter und Warteschlange, live |
| `POST /api/v1/subtitles/providers/reset` | Sperren aufheben; sagt, welche gesperrt waren |
| `POST /api/v1/subtitles/search` | Suchen lassen (`kind`, `id`, `season`, `episode`, `episode_id`, `language`), antwortet `202` |
| `GET /api/v1/subtitles/movies/{id}/candidates`, `GET …/episodes/{id}/candidates` | Treffer der Anbieter |
| `POST /api/v1/subtitles/movies/{id}/candidates/{candidate}`, `POST …/episodes/{id}/candidates/{candidate}` | Einen Treffer laden |

Sprachen heißen wie in Bazarr: `de`, `en:forced` (erzwungen), `en:hi` (für Hörgeschädigte).

## Die Demo-Welt

Mit `FILMARR_DEMO=1` fehlen einem Film deutsche Untertitel und der Serie „Shōgun“ in vier
Folgen erzwungene englische, in zweien auch deutsche. Ein Anbieter ist gesperrt, die
Warteschlange hat zwei fertige Suchen, und „Selbst wählen“ zeigt je Sprache drei Treffer.
Suchen, Laden und Sperren aufheben lehnt die Demo ab, wie alles, was in einem Dienst etwas
ändern würde. Bilder: `/mnt/project-files/filmarr/untertitel/`.

## Von Claude gewählt

Nicht abgestimmt, im Probebetrieb prüfen:

- Am längsten fehlend zuerst; die Seite lädt 50 Zeilen auf einmal.
- Eine Staffel wird Folge für Folge beauftragt, höchstens 50 Folgen je Knopfdruck. Eine
  einzelne Folge wird auch gesucht, wenn ihr nichts fehlt.
- Zwei Minuten nach einem Auftrag liest Filmarr neu; bis dahin zeigt die Seite den alten Stand.
- Die Ereignisse der Eingriffe werden mitbenutzt, statt eigene einzuführen; nur das Aufheben der
  Sperren ist neu.
- Der Link „In Bazarr öffnen“ einer Zeile geht nach `/movies/{id}` und `/series/{id}` auf der
  Adresse der Verbindung.
- „Selbst wählen“ wartet in derselben Anfrage auf Bazarrs manuelle Suche, wie beim Eingriff.
- `search_subtitles` fragt nicht nach, bevor es sucht, und sagt „fehlt nichts“, ohne Bazarr zu
  fragen, wenn Filmarrs Abschrift (alle 15 Minuten) nichts Fehlendes kennt.

## Für den Probebetrieb offen

Alles lief nur gegen den nachgebauten Bazarr und die Demo-Welt.

- Ob die Links nach Bazarr (`/movies/{id}`, `/series/{id}`) bei einem echten Bazarr stimmen.
- Wie lange die manuelle Suche wirklich dauert, und ob drei Minuten reichen.
- Ob Bazarr beim Suchen einer einzelnen Sprache (`language`) auch Untertitel lädt, die nicht
  als fehlend gelten, und ob „erzwungen“ und „für Hörgeschädigte“ dabei richtig ankommen.
- Was Bazarr zu „Sperren aufheben“ sagt, wenn kein Anbieter gesperrt ist, und ob die geschätzte
  Zeit „bis etwa“ zu Bazarrs eigener Anzeige passt.
- Wie die Warteschlange aussieht, wenn eine Staffel mit vielen Folgen beauftragt wird.
- Ob Hermes `search_subtitles` bei „da fehlen die Untertitel“ von selbst nimmt und die
  Sprache richtig angibt.
- Die Sprachkürzel eines echten Bazarr (etwa `pb` für brasilianisches Portugiesisch) und wie die
  Seite sie nennt.
