# Qualitätsregeln

Filmarr hält fest, wie scharf, wie groß und in welcher Sprache Filme und Serien sein sollen
(FP-21.4), und trägt das als Profil **„Filmarr“** in Radarr, Sonarr und Bazarr ein. Gemeint ist
zum Beispiel: „1080p reicht, kein 4K“, „ein Film nicht über 15 GB“, „Ton immer Deutsch und
Englisch, gibt es nur Englisch, dann Englisch“, Untertitel auf Deutsch und Englisch.

**Standardmäßig aus.** Solange der Schalter aus ist, ändert Filmarr in Radarr, Sonarr und Bazarr
nichts, auch nicht beim Start. Ausschalten löscht nichts: Das Profil und die Titel darauf bleiben,
wie sie sind, Filmarr hält sie nur nicht mehr aktuell.

Code: `backend/src/filmarr/core/quality/` (`plan.py` macht aus den Regeln, was die Dienste
bekommen, `service.py` schreibt es und stellt Titel um), Adapter `integrations/managers/profiles.py`
und `integrations/subtitles/bazarr.py`, Einstellungs-Abschnitt `quality`
(`core/settings/sections/quality.py`), Job `quality.sync` (`jobs/handlers/quality.py`), API
`api/v1/quality.py`, Seite `frontend/src/routes/settings/quality/`, Bausteine unter
`frontend/src/lib/quality/`. Es gibt keine Migration: Filmarr speichert nur die Einstellungen,
das Profil selbst liegt in den Diensten.

## Einschalten

1. **Einstellungen → Qualität:** Regeln einstellen, „Qualitätsregeln anwenden“ einschalten,
   speichern.
2. **„Jetzt abgleichen“** (sonst spätestens nach sechs Stunden): Filmarr legt das Profil
   „Filmarr“ samt seinen Formaten in Radarr und Sonarr an und das Sprachprofil „Filmarr“ in
   Bazarr. Dabei wird **kein Titel umgestellt.**
3. **„Auf Titel anwenden …“:** stellt die vorhandenen Filme und Serien auf das Profil um. Die
   Seite sagt vorher, wie viele es je Dienst sind, und fragt mit einem zweiten Knopf nach.
4. **Neue Titel:** In Seerr beim Radarr- und beim Sonarr-Server das Standardprofil „Filmarr“
   einstellen (Server öffnen, „Test“ drücken, damit Seerr das neue Profil kennt, Standardprofil
   wählen, speichern). Solange es anders ist, warnt die Karte „Stand in den Diensten“ mit dem Namen
   des Servers. Ein Titel, den Seerr mit einem anderen Profil anlegt, wechselt erst bei „Auf Titel
   anwenden“. Bazarr bekommt das Profil beim Abgleich als Standard für neue Filme und Serien.

Filmarr stellt neue Titel nicht von sich aus um und ändert Seerr nicht. Hermes fragt über Seerr an
([hermes.md](hermes.md)) und bekommt damit das Standardprofil von dort.

## Was aus den Regeln wird

| Regel | Radarr und Sonarr | Bazarr |
| --- | --- | --- |
| Kleinste und größte Auflösung | **Eine** Stufe im Profil mit allen echten Qualitäten von der kleinsten bis zur größten Auflösung; je schärfere Auflösung ein paar Punkte (`Filmarr: Auflösung 1080p`). Was schärfer ist als die größte, ist nicht erlaubt und wird nie geladen, steht aber im Profil ganz oben, damit eine vorhandene Datei bleibt | – |
| Bessere Fassungen nachladen | „Upgrades erlaubt“ im Profil, sonst bleibt, was einmal da ist | – |
| Ton: Sprachen in Reihenfolge, Originalsprache | Je Sprache ein eigenes Format `Filmarr: Audio de`, dazu `Filmarr: Audio Original` für die Originalsprache des Titels; die Punkte steigen mit dem Rang | – |
| Nur Fassungen in diesen Sprachen | Mindestpunktzahl des Profils | – |
| Größte Größe für Film, Folge, Staffelpaket | Je Art ein Format mit −100 000 Punkten (`Filmarr: Film zu groß`, `Folge zu groß`, `Staffel zu groß`) | – |
| Untertitelsprachen | – | Sprachprofil „Filmarr“, die Sprachen in der gewählten Reihenfolge |
| Kein Untertitel in einer Sprache, die der Ton hat | – | „Nicht, wenn die Tonspur es schon hat“ je Sprache (`audio_exclude`) |

### Auflösung

Radarr und Sonarr ordnen erst nach der **Qualität** des Profils und erst danach nach den Punkten
der Formate. Damit die Sprache vor der Auflösung entscheidet, legt Filmarr **eine einzige Stufe**
an (zum Beispiel „720p-1080p“) und steckt alle echten Qualitäten dieser Auflösungen hinein (HDTV,
WEB, Bluray, Remux). In einer Stufe sind sie gleich, also entscheiden die Punkte der Formate. Die
Auflösung bringt dort nur **wenige Punkte**: Jede Auflösung über der kleinsten bekommt 10 Punkte
mehr als die darunter (bei 480p bis 2160p also `Filmarr: Auflösung 720p` 10, 1080p 20, 2160p 30), jede Sprache mindestens 100.

- **Gleiche Sprachen: die schärfere Fassung gewinnt.** Deutsch in 1080p schlägt Deutsch in 720p.
- **Bessere Sprache schlägt höhere Auflösung.** Gibt es einen Film in 1080p nur auf Englisch und in
  720p auf Deutsch, nimmt Radarr die deutsche 720p-Fassung (400 gegen 200 + 10 Punkte).
- Nicht aufgenommen werden Qualitäten, die niemand will: Kamera-, Telesync- und Telecine-Kopien,
  Workprints, Screener, regionale DVDs, Mitschnitte aus dem Fernsehen (Raw-HD, TV-Raw),
  Disc-Abbilder (BR-Disk), Unbekanntes. Eine DVD zählt als 480p.
- **Was unter der kleinsten Auflösung liegt**, und das Unerwünschte sind nicht erlaubt und stehen
  im Profil ganz unten: Sie werden nie geladen, und eine vorhandene Datei dieser Art zählt als schlechter
  als alles Erlaubte, wird also ersetzt, sobald es eine Fassung nach den Regeln gibt.
- **Was über der größten Auflösung liegt** (etwa 2160p bei größter Auflösung 1080p), ist nicht
  erlaubt und wird nie geladen. Diese Qualitäten stehen im Profil aber ganz **oben**, nicht unten, denn die
  Dienste ordnen auch nicht angehakte Qualitäten nach ihrem Platz in der Liste: Eine vorhandene
  4K-Datei zählt so als besser als alles Erlaubte, wird weder ersetzt noch nachgesucht und
  verschwindet nicht durch „Auf Titel anwenden“.
- Das Ziel („Cutoff“) ist die Stufe. Die Zielpunkte (alle gewählten Sprachen und die schärfste
  Auflösung) begrenzen nur, wie weit eine neu erscheinende Fassung noch als Verbesserung zählt.
  Die „Cutoff Unmet“-Liste der Dienste enthält nur Dateien, deren Qualität **vor** der Stufe
  steht (zu klein oder Unerwünschtes); eine Datei in der Stufe, auch mit schlechter Sprache oder
  über dem Größenlimit, steht dort nie.
- **Propers und Repacks gehen vor den Punkten.** Radarr und Sonarr vergleichen bei „Propers und
  Repacks: Bevorzugen und upgraden“ (Vorgabe, gilt für alle Profile) zuerst die Revision einer
  Fassung (PROPER, REPACK) und erst danach die Punkte der Formate. Mit der Vorgabe kann eine
  Repack-Fassung in schlechterer Sprache eine deutsche ersetzen oder blockieren. Abhilfe: in
  Radarr und Sonarr unter Einstellungen → Medienverwaltung „Propers und Repacks“ auf „Do Not
  Prefer“ stellen. Das ist eine Einstellung für alle Profile; Filmarr ändert sie nicht.

### Ton

Jede gewünschte Sprache ist ein Format, das Radarr und Sonarr aus dem Namen der Fassung lesen.
Die Punkte sind Zweierpotenzen mal 100, die erste Sprache am meisten, die Originalsprache zuletzt:
Jede Sprache zählt mehr als alle späteren zusammen: Eine Fassung mit der ersten Sprache schlägt
jede, die nur spätere hat, und bei gleicher erster Sprache gewinnt die mit mehr der weiteren.
Beispiel mit den Vorgaben (Deutsch, Englisch, Original):

| Fassung (Originalsprache weder Deutsch noch Englisch) | Punkte | Folge |
| --- | --- | --- |
| Ton Deutsch und Englisch | 600 | die beste Wahl |
| Ton Deutsch | 400 | |
| Ton Englisch | 200 | wird genommen, wenn es nichts Deutsches gibt |
| Nur die Originalsprache des Titels, etwa Koreanisch | 100 | wird genommen, wenn es nichts anderes gibt |
| Keine dieser Sprachen | 0 | unter der Mindestpunktzahl 100, wird abgelehnt |

Dazu kommen höchstens 30 Punkte für die Auflösung ([oben](#auflösung)). Sie entscheiden nur
zwischen Fassungen mit gleicher Sprache und reichen allein nie für die Mindestpunktzahl.

- Mit „Nur Fassungen in diesen Sprachen“ aus ist die Mindestpunktzahl 0: Auch eine Fassung ohne
  diese Sprachen wird genommen, wenn es nichts Besseres gibt; die Sprachen entscheiden dann nur
  die Reihenfolge.
- Mit „Originalsprache … als letzte Wahl“ aus fällt das Format der Originalsprache weg, die
  Mindestpunktzahl ist dann die der letzten gewählten Sprache.
- Sagt der Name einer Fassung keine Sprache, gilt sie als Fassung in der Originalsprache des
  Titels. Eine einfache englische Fassung eines englischen Films zählt so als Englisch.
- Wie Radarr 7.0.3 und Sonarr 4.0.20 die Namen lesen, zeigt ihr `GET /api/v3/parse`: „German DL“
  ergibt Deutsch und Original, „German ENG“ Deutsch und Englisch, „GERMAN“ allein Deutsch.
  **„MULTi“ allein und ein Name ohne Sprachangabe ergeben „Unbekannt“**, ein „MULTi“ ohne weiteren
  Hinweis zählt hier also nicht als Deutsch.
- Nach „Bessere Fassungen nachladen“ nimmt Radarr oder Sonarr eine neu erscheinende Fassung, die
  mehr Punkte hat als die vorhandene, solange die vorhandene unter den Zielpunkten (alle
  gewählten Sprachen und die schärfste Auflösung) liegt. Eine eigene Suche nach besseren
  Fassungen für vorhandene Titel gibt es nicht ([unten](#von-claude-gewählt)). Ob die Zielpunkte
  erreichbar sind, hängt am Titel (eine Fassung mit allen Sprachen gibt es nicht immer);
  unerreichbar ist harmlos.
- Die Sprache des Profils selbst steht in Radarr auf „Beliebig“; die Formate entscheiden.

### Größe

Je Art ein Limit in GB: Film, einzelne Folge, Staffelpaket (ein Paket mit der ganzen Staffel).
**0 heißt kein Limit.** Ein Paket mit mehreren Folgen, aber nicht der ganzen Staffel, hat kein
Limit. Radarr und Sonarr vergleichen die Größe der **ganzen Fassung**; ein Staffelpaket ist eine
Fassung. Eine Fassung über dem Limit bekommt −100 000 Punkte, liegt damit unter jeder
Mindestpunktzahl und wird nicht geladen. Darunter gelten die eigenen Regeln der Dienste
(Protokoll, Alter, Größe).

- **Eine vorhandene Datei zählt wie eine Fassung:** Eine Datei über dem Limit hat −100 000 Punkte
  und gilt als schlechter als jede Fassung innerhalb des Limits, auch als eine mit schlechterer
  Sprache. Radarr und Sonarr ersetzen sie dann, sobald eine Fassung die Mindestpunktzahl erreicht.
  Das gilt nur, wenn „Bessere Fassungen nachladen“ an ist; sonst ersetzen die Dienste nichts. Das
  folgt daraus, dass die Größe über Punkte läuft. Wer es nicht will, setzt das Limit auf 0.
- **Folgen mit Datum statt Nummer** (tägliche Sendungen) erkennt Sonarr nicht als einzelne Folge;
  für sie gilt das Limit „Einzelne Folge“ nicht.

Radarrs und Sonarrs eigene Größengrenzen je Minute („Quality Definitions“) benutzt Filmarr
nicht: Sie gelten für alle Profile zugleich und würden auch deine anderen Profile ändern.

### Untertitel

Bazarr bekommt ein Sprachprofil „Filmarr“ mit den Sprachen in der gewählten Reihenfolge und
ohne Grenze („Cutoff“): Alle Sprachen werden gesucht. Mit „Keinen Untertitel in einer Sprache, die
der Ton schon hat“ lässt Bazarr eine Sprache aus, die die Tonspur des Titels hat. Sind alle vier
Untertitelsprachen leer, ändert Filmarr in Bazarr nichts (die Karte sagt „Übersprungen“).

## Abgleich

Der Job `quality.sync` ([jobs.md](jobs.md)) läuft einmal nach dem Start und danach alle sechs
Stunden, **nur bei eingeschalteten Regeln**. „Jetzt abgleichen“ in der Oberfläche macht dasselbe
sofort. Er schreibt nur, was in einem Dienst anders ist, und lässt alles andere in Ruhe:

- Er fasst nur an, was „Filmarr“ heißt: das Profil „Filmarr“ und Formate mit dem Anfang
  `Filmarr: `. Andere Profile und Formate bleiben unberührt. Gibt es ein Profil, das schon
  „Filmarr“ heißt, übernimmt Filmarr es und überschreibt es.
- Er legt zuerst die Formate an, dann das Profil, das sie bewertet, und löscht danach Formate
  von Filmarr, die nicht mehr gebraucht werden (wer zum Beispiel eine Sprache abwählt).
- **Änderungen von Hand** am Profil „Filmarr“ oder an seinen Formaten überschreibt der nächste
  Abgleich, spätestens nach sechs Stunden.
- Ein Dienst, der nicht antwortet, hält die anderen nicht auf; die Karte „Letzter Abgleich“ zeigt
  je Dienst „Geschrieben“, „Unverändert“, „Übersprungen“ (nicht verbunden, keine Untertitelsprache)
  oder „Fehlgeschlagen“ mit dem Grund. Schlägt ein Lauf des Jobs fehl, wiederholt er ihn nicht;
  der nächste Lauf kommt ohnehin.
- Bazarr: Der Abgleich schreibt die Sprachprofile von Bazarr als Ganzes (Bazarr kennt kein Ändern
  einzelner Profile) und schickt dabei die anderen unverändert mit. Er setzt „Filmarr“ als
  Standard für neu angelegte Filme und Serien. Eine Untertitelsprache, die in Bazarr noch nicht
  eingeschaltet ist, schaltet er dabei ein. Jede Sprache im Profil bekommt auch das Feld
  `audio_only_include` („Nur wenn die Tonspur es hat“, aus), das Bazarr beim Suchen fehlender
  Untertitel ohne Vorgabe liest: Fehlt es, bricht diese Suche mit einem Fehler ab. Ein Profil von
  Filmarr, dem es fehlt, schreibt der Abgleich neu.

## Auf Titel anwenden

„Auf Titel anwenden …“ (`POST /api/v1/quality/apply`) macht einen Abgleich und stellt dann **jeden
Titel, der nicht auf dem Profil steht**, darauf um, auch einen, den jemand auf ein eigenes Profil
gelegt hat. Darum die Nachfrage mit der Zahl je Dienst, und die Karte zeigt, auf welchen Profilen
die anderen stehen.

- Es ändert **nur die Zuweisung des Profils** (Radarr `PUT /api/v3/movie/editor`, Sonarr
  `PUT /api/v3/series/editor`, Bazarr `POST /api/movies` und `POST /api/series`), bei Radarr und
  Sonarr je 200 Titel in einem Aufruf, bei Bazarr je 25 (Bazarr prüft dabei jeden Titel neu; bei
  einem großen Bestand dauert ein Aufruf Minuten). Keine Datei wird gelöscht oder ersetzt, keine
  Überwachung geändert, keine Suche angestoßen. Eine vorhandene Datei über der größten Auflösung
  (etwa 4K) bleibt und wird nicht ersetzt. Eine vorhandene Datei unter der kleinsten Auflösung,
  über dem Größenlimit oder ohne gewünschte Sprache zählt als schlechter; Radarr und Sonarr
  ersetzen sie, wenn „Bessere Fassungen nachladen“ an ist und später eine bessere Fassung nach den
  Regeln erscheint. Nur eine Datei unter der kleinsten Auflösung (oder von unerwünschter Art)
  steht auch in der Liste „Cutoff Unmet“ der Dienste. Filmarr löscht nichts.
- Die Zahlen vor dem Umstellen holt Filmarr bei **jedem** verbundenen Dienst; antwortet einer nicht,
  zeigt die Seite den Fehler (`502`) und stellt nichts um, bis er wieder antwortet. Bazarr zählt
  nicht mit, solange keine Untertitelsprache gewählt ist: Dort ändert Filmarr nichts.
- Geht ein Dienst nicht, melden die anderen trotzdem, was sie umgestellt haben; der Dienst steht
  unter `failed`, auch wenn schon der Abgleich der Regeln scheiterte. Bricht das Umstellen mitten
  im Bestand ab (der Dienst antwortet nicht mehr), bleibt, was schon umgestellt war, in `moved`,
  im Verlauf und in Filmarrs Abschrift; der Rest steht unter `failed`. Ein zweiter Aufruf stellt
  nur noch um, was fehlt.
- Filmarr trägt die umgestellten Titel gleich in seiner Abschrift ein, damit „Titel auf dem
  Profil“ sofort stimmt, und stößt den Abgleich der Titel mit Radarr und Sonarr an, der dasselbe findet.
- **Es läuft immer nur ein Abgleich oder Umstellen.** Ein zweiter Knopfdruck (auch in einem anderen
  Fenster) während des ersten wird mit `409` und `code` `busy` abgelehnt; der Job `quality.sync`
  lässt dann seine Runde aus, denn beides schreibt die Regeln selbst. Das Umstellen läuft in der Anfrage selbst und dauert bei einem großen
  Bestand Minuten, vor allem in Bazarr. Kappt ein Reverse-Proxy die Anfrage vorher, arbeitet Filmarr
  weiter; der Verlauf zeigt am Ende, was umgestellt wurde.
- Im Verlauf steht `quality.applied` mit der Zahl je Dienst und mit den Profilen, auf denen die
  Titel vorher standen (`from`, auch für Bazarr; leerer Name: kein Profil). Wer zurück will, findet
  dort die Namen. **Titel ohne Profil in Bazarr** bekommen mit „Filmarr“ erstmals Untertitel
  gesucht; das ist gewollt, steht aber so in `from`.

## Einstellungen

Abschnitt `quality`, Reiter Einstellungen → Qualität:

| Feld | Vorgabe | Wirkung |
| --- | --- | --- |
| `enabled` | aus | Regeln anwenden. Aus: Filmarr ändert in den Diensten nichts |
| `min_resolution` | 720 | Kleinste Auflösung (480, 720, 1080, 2160) |
| `max_resolution` | 1080 | Größte Auflösung; die kleinste darf nicht darüber liegen |
| `upgrades` | an | Bessere Fassungen nachladen |
| `max_movie_gb` | 15 | Film: größte Fassung in GB (0 = kein Limit) |
| `max_episode_gb` | 4 | Einzelne Folge: größte Fassung in GB (0 = kein Limit) |
| `max_season_gb` | 50 | Staffelpaket: größte Fassung in GB (0 = kein Limit) |
| `audio_languages` | `de`, `en` | Gewünschte Tonsprachen, die wichtigste zuerst, bis zu vier, jede nur einmal |
| `audio_original` | an | Originalsprache des Titels als letzte Wahl |
| `audio_required` | an | Nur Fassungen in einer dieser Sprachen |
| `subtitle_languages` | `de`, `en` | Untertitelsprachen für Bazarr, bis zu vier; leer = Bazarr bleibt |
| `subtitle_skip_if_audio` | an | Keinen Untertitel in einer Sprache, die der Ton schon hat |

Die Sprachen sind Deutsch, Englisch, Französisch, Spanisch, Italienisch, Niederländisch,
Portugiesisch, Russisch, Polnisch, Türkisch, Japanisch, Koreanisch, Chinesisch, Schwedisch,
Dänisch und Finnisch (Kürzel nach ISO 639-1, `core/quality/languages.py`). Eine unbekannte oder
doppelte Sprache und eine kleinste Auflösung über der größten lehnt Filmarr beim Speichern mit 422
ab; die Seite zeigt es am Feld.

## Seite

**Einstellungen → Qualität** (`/settings/quality`, Reiter 48, nach „Eingriffe“): oben das Formular
mit den Feldern oben, darunter die Karte **„Stand in den Diensten“**:

- Je Dienst, ob er verbunden und erreichbar ist, ob das Profil „Filmarr“ schon drin ist und wie
  viele Titel darauf stehen („Titel auf dem Profil: 12 von 40“, dazu die Profile der anderen).
  Die Zahlen für Radarr und Sonarr kommen aus Filmarrs Abschrift, Bazarr nennt sie selbst.
- Wenn Seerr neuen Titeln ein anderes Profil gibt als „Filmarr“, ein Hinweis mit dem Namen des
  Servers. Gilt für den Standardserver ohne 4K je Dienst.
- „Jetzt abgleichen“, „Auf Titel anwenden …“ und der letzte Abgleich je Dienst.
- Ausgeschaltet zeigt die Karte nur, dass Filmarr nichts ändert.

Sie ist wie alle neuen Einstellungsseiten nur für Admins; Leser sehen sie nicht
([personen.md](personen.md#leser)).

## API

Die Regeln sind der Abschnitt `quality` der Einstellungen (`GET` und `PATCH
/api/v1/settings/quality`, [einstellungen.md](einstellungen.md)). Alles andere unter
`/api/v1/quality`, nur für Admins:

| Aufruf | Zweck |
| --- | --- |
| `GET /quality` | Stand: `enabled`, je Dienst `connected`, `profile_id` (Profil „Filmarr“ im Dienst, sonst `null`), `counts` (`on_profile`, `total`, `to_move`, `by_profile`) und `error`; `seerr` (Standardprofil je Standardserver und `ok`), `seerr_error`, `last` (letzter Abgleich seit dem Start von Filmarr). Fragt die Dienste, braucht darum einen Moment |
| `POST /quality/sync` | Regeln jetzt in die Dienste schreiben, kein Titel wird umgestellt. Antwort: `at`, `actor`, `outcomes` (je Dienst `state`, `changed`, `profile_id`, `reason`, `error`) |
| `GET /quality/apply/plan` | Wie viele Titel nicht auf dem Profil stehen, je Dienst (`radarr`, `sonarr`, `bazarr`), so wie die Dienste es jetzt sagen. Ändert nichts |
| `POST /quality/apply` | Abgleich, dann alle Titel umstellen. Antwort: `report`, `moved` (je Dienst), `failed` (Dienst und Grund) |

`409 {"detail": {"code": "disabled"}}`, wenn die Regeln aus sind, und `409` mit `code` `busy`,
wenn gerade ein Abgleich oder Umstellen läuft; `502` mit `code` `unreachable`, wenn ein Dienst
sich für die Zahlen nicht fragen lässt. Ein Dienst, dessen gespeicherte Zugangsdaten sich nicht
mehr lesen lassen (Schlüssel getauscht), zählt wie ein Dienst, der nicht antwortet. Die Meldung ist englisch,
für das Protokoll; die Seite übersetzt den Code.

## Verlauf und Benachrichtigungen

Beide Ereignisse gehören zur Gruppe Aktivität ([benachrichtigungen.md](benachrichtigungen.md)),
der Link führt zu Einstellungen → Qualität. Sie erscheinen im Verlauf mit der Person, die es
ausgelöst hat (`system` beim Job).

- `quality.synced` („Die Qualitätsregeln wurden abgeglichen: Radarr (Formate, Profil), …“), nur
  wenn etwas geschrieben wurde, auch wenn der Lauf danach abbrach (der Dienst steht dann als
  fehlgeschlagen im Bericht, mit dem, was schon geschrieben war). Ein Lauf ohne Änderung bleibt
  stumm.
- `quality.applied` („Das Profil „Filmarr“ wurde auf Titel angewendet: 28 in Radarr, 7 in
  Sonarr“, bei einem Fehler mit „; fehlgeschlagen: Sonarr“) mit `moved`, `from` (die Profile der
  Titel vorher) und `failed`.

## Von Claude gewählt

Nicht abgestimmt, im Probebetrieb prüfen:

- **Ein Profil „Filmarr“**, das Filmarr ganz besitzt, mit festem Namen; Formate mit dem Anfang
  `Filmarr: `. Kein Profil je Film oder Serie, keine zweite Sorte (etwa ein 4K-Profil).
- **Die Vorgaben:** 720p bis 1080p, Upgrades an, Film 15 GB, Folge 4 GB, Staffelpaket 50 GB,
  Ton Deutsch und Englisch plus Original, nur diese, Untertitel Deutsch und Englisch ohne
  Untertitel, wo der Ton die Sprache schon hat. Ein Limit von 0 schaltet es ab.
- **Sprache geht vor Auflösung.** Das Profil hat eine einzige Qualitätsstufe; die Auflösung gibt nur
  10 Punkte je Auflösung über der kleinsten, weit weniger als jede Sprache. Innerhalb der Stufe sind alle Quellen (HDTV, WEB,
  Bluray, Remux) gleich. Was schärfer ist als die größte Auflösung, steht nicht erlaubt ganz oben
  im Profil, damit eine vorhandene 4K-Datei bleibt.
- **Mehr Sprachen sind besser, die frühere zählt mehr:** Deutsch und Englisch in einer Fassung
  schlägt Deutsch allein, aber Deutsch allein schlägt Englisch mit Original; die Originalsprache
  zählt immer am wenigsten. Eine Fassung ohne Sprachangabe im Namen gilt als
  Originalsprache.
- **Größe über Punkte** statt über die Größengrenzen der Dienste, und je Art ein Limit
  (Film, Folge, Staffelpaket). Ein Paket mit einigen Folgen hat kein Limit, ebenso eine Folge mit
  Datum statt Nummer. Eine vorhandene Datei über dem Limit zählt als schlechter als jede Fassung
  innerhalb des Limits, auch mit schlechterer Sprache.
- **Untertitel ohne Grenze** und ohne Untertitel für die Sprache der Tonspur.
- **Kein Umstellen von selbst.** „Auf Titel anwenden“ ist ein eigener Klick mit Nachfrage und
  stellt auch Titel um, die auf einem anderen Profil standen. Neue Titel bekommen das Profil nur
  über Seerrs Standardprofil (und Bazarrs Standard), nicht von Filmarr.
- **Eigene Ereignisse** `quality.synced` und `quality.applied` statt `action.*`: Beide nennen die
  Person oder `system` als Auslöser und halten fest, was in den fremden Diensten geändert wurde.
- **Kein Knopf „Nach besseren Fassungen suchen“** für schon vorhandene Titel; das gehört zu FP-21.2
  (Nachrüsten). Radarr und Sonarr finden bessere Fassungen beim Eintreffen neuer Releases (RSS)
  oder bei einer Suche von Hand in ihnen; ihre Liste „Cutoff Unmet“ zeigt nur Dateien unter der
  kleinsten Auflösung.
- **Keine neue Hermes-Funktion.** Der Agent fragt weiter über Seerr an.
- **Die Seite in den Einstellungen** als Reiter, nicht als eigene Seite der Seitenleiste.

## Für den Probebetrieb offen

Geprüft wurde gegen echte, lokal gestartete Dienste (Radarr 7.0.3, Sonarr 4.0.20, Bazarr 1.6.2):
Profil und Formate schreiben und zurücklesen (Radarr und Sonarr nehmen die Stufe, die Formate
für die Auflösung und die nicht angehakten Qualitäten oben an und behalten die Reihenfolge), ein
zweiter Abgleich ohne Änderung, die Aufrufe zum Umstellen mit leeren und unbekannten Titeln, die
Formate gegen Namen von Fassungen (`GET /api/v3/parse`) und im Browser die Seite, das Speichern,
der Abgleich und die Nachfrage. Die Antworten der beiden Dienste nach dem Schreiben liegen als
Aufnahme in den Tests (`backend/tests/quality/test_recorded.py`): Ein Abgleich, der sie sieht,
schreibt nichts. Die Testdienste hatten **keine Titel** (sie erreichten ihre Titeldatenbank
nicht), darum ist nichts an einem echten Titel erprobt.

- Ob „Auf Titel anwenden“ bei einem echten Bestand klappt (Radarr, Sonarr, Bazarr) und wie viele Titel
  vorher auf anderen Profilen standen. Im Verlauf steht, auf welchen.
- Ob eine Repack-Fassung in schlechterer Sprache trotz der Punkte eine deutsche ersetzt oder
  blockiert (erwartet bei „Propers und Repacks“ auf der Vorgabe, aus dem Quelltext der Dienste
  abgeleitet, nicht an einem Titel gesehen), und ob „Do Not Prefer“ es behebt.
- Ob das Format „Audio Original“ auch auf vorhandene Dateien passt (bei Fassungen tut es das);
  sonst bekäme eine Datei ohne Sprachangabe 100 Punkte weniger als eine Fassung gleicher Art.
- Ob Radarr und Sonarr danach die Fassungen so wählen wie hier beschrieben: Sprachreihenfolge,
  das Größenlimit (auch für Staffelpakete), nur 720p und 1080p, Upgrades bis zum Ziel. Besonders
  prüfen: wie sich eine Fassung ohne Sprachangabe oder mit „MULTi“ allein verhält (sie zählt als
  Originalsprache, bei einem deutschen Film also als Deutsch) und ob „German DL“ (Deutsch und
  Original) bei einem englischen Film so punktet wie gedacht. Dass „Unbekannt“ als Originalsprache
  gilt, ist die Annahme der Dienste und hier nur am Namen geprüft, nicht an einem Titel.
- Was mit einer vorhandenen Datei passiert, deren Qualität im Profil nicht erlaubt ist, besonders
  eine 2160p-Datei bei größter Auflösung 1080p. Erwartet: Sie bleibt liegen, weil ihre Qualität
  im Profil ganz oben steht. Das folgt aus dem Quelltext und der Dokumentation der Dienste (sie
  ordnen nach dem Platz in der Liste, auch bei nicht angehakten Qualitäten); an einem echten
  Titel ist es nicht geprüft. Ersetzt Radarr sie trotzdem, hilft vorerst „Größte Auflösung“ auf
  2160.
- Ob eine vorhandene Datei über dem Größenlimit oder unter der kleinsten Auflösung wirklich
  ersetzt wird, sobald eine Fassung nach den Regeln erscheint (erwartet: ja, aber nur bei
  „Bessere Fassungen nachladen“ an, und auch wenn deren Sprache schlechter ist).
- Das Format für Folge und Staffelpaket nutzt eine Bedingung („Release-Typ“), die nur Sonarr
  4.0.20 geprüft hat; ein älteres Sonarr 4 könnte den Abgleich mit einer Fehlermeldung ablehnen.
  Ob Sonarr bei zu großem Staffelpaket auf einzelne Folgen ausweicht, ist nicht erprobt.
- Titel, deren Originalsprache der Dienst nicht kennt („Unbekannt“): Eine Fassung ohne Sprachangabe
  bekommt dann 0 Punkte und wird bei „Nur Fassungen in diesen Sprachen“ abgelehnt.
- Sprachangaben, die ein Indexer mitschickt, hat Filmarr nicht untersucht; die Formate lesen den
  Namen der Fassung.
- Bazarr: Filmarr liest die Sprachprofile und schreibt sie danach als Ganzes zurück; ändert
  jemand in der Zwischenzeit ein Profil in Bazarr, geht die Änderung verloren (selten, nicht
  abgesichert). „Nicht, wenn die Tonspur es schon hat“ wirkt nur, wenn Bazarr die Tonsprachen des
  Titels kennt. Das Umstellen vieler Titel kann Minuten dauern.
- Ob Seerr das neue Profil nach „Test“ im Server anbietet, und ob eine Anfrage danach in Radarr
  oder Sonarr mit „Filmarr“ ankommt, auch eine über Hermes.
- Ob Bazarr bei einem deutschen Film wirklich keinen deutschen Untertitel sucht, und ob ein neu
  angelegter Titel Bazarrs Standardprofil bekommt.
- Ob ein Abgleich alle sechs Stunden genügt, oder ob ein sofortiger Lauf nach dem Speichern der
  Einstellungen besser wäre (heute: „Jetzt abgleichen“ oder warten).
