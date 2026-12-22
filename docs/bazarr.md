# Bazarr

Über Bazarr weiß Filmarr, wo Untertitel fehlen und ob die Anbieter gerade liefern. Es kann die
Suche anstoßen und einen Treffer von Hand laden. Dieser Schritt bringt nur den Adapter: keine
Tabellen, keine API-Routen, keine Oberfläche. Der Kern (Abgleich, Übersicht, Seite
„Untertitel“) und Hermes bauen darauf auf.

Code: `backend/src/filmarr/integrations/subtitles/` (`base.py` mit der Schnittstelle
`SubtitleManager` und den Datentypen, `bazarr.py` mit dem Adapter). Tests:
`backend/tests/integrations/subtitles/`.

## Verbindung

| Feld | Bedeutung |
| --- | --- |
| Adresse | So erreicht Filmarr Bazarr, zum Beispiel `http://bazarr:6767`. Ein Unterpfad geht auch (`https://media.example.org/bazarr`). |
| API-Key | In Bazarr unter Settings → General → Security. Filmarr schickt ihn im Header `X-API-KEY`. |
| Option `radarr_connection_id` | Kennung der Radarr-Verbindung in Filmarr, deren Filme dieses Bazarr betreut. |
| Option `sonarr_connection_id` | Dasselbe für Sonarr. |

Bazarr kennt Filme und Folgen nur über ihre Kennung in Radarr und Sonarr. Weil es davon mehrere
Instanzen geben kann, sagen die beiden Optionen, welche gemeint ist. Der Adapter reicht sie als
`radarr_connection_id` und `sonarr_connection_id` weiter und benutzt sie selbst nicht. Die
Optionen pflegt „Verbindungen verwalten“ (FP-04), die Zuordnung zu Titeln macht der Kern (FP-11).

`status()` fragt `system/status` ab. Das belegt Adresse und API-Key und liefert die Version.
Einen Namen der Instanz gibt die API nicht her. Ist Bazarr nicht erreichbar oder der Key
falsch, antwortet `status()` mit `ok=False` und einer Meldung, alle anderen Methoden werfen.

## Was der Adapter kann

| Methode | Aufruf bei Bazarr | Liefert |
| --- | --- | --- |
| `status()` | `GET system/status` | Version, und ob der Key gilt |
| `health()` | `GET system/health` | Was Bazarr selbst als Problem meldet (Ordner nicht erreichbar, kein Sprachprofil) |
| `counters()` | `GET badges`, je ein `GET movies/wanted` und `episodes/wanted` | Zähler für die Übersicht, siehe unten |
| `providers()` | `GET providers` | Je Anbieter: liefert er, sonst warum nicht und bis wann gesperrt |
| `reset_providers()` | `POST providers` (`action=reset`) | Hebt alle Sperren auf |
| `wanted_movies(page, page_size)` | `GET movies/wanted` | Filme mit fehlenden Untertiteln, seitenweise |
| `wanted_episodes(page, page_size)` | `GET episodes/wanted` | Folgen mit fehlenden Untertiteln, seitenweise |
| `movie(radarr_id)` | `GET movies?radarrid[]=` | Stand eines Films: vorhandene Untertitel (eingebettet oder Datei), fehlende, Tonspuren, Sprachprofil |
| `series(sonarr_series_id)` | `GET series?seriesid[]=` | Stand einer Serie: Sprachprofil, Tonspuren, Zahl der Folgen mit Datei und mit Lücken |
| `episodes(sonarr_series_id)` | `GET episodes?seriesid[]=` | Stand aller Folgen einer Serie, erste Staffel zuerst |
| `episode(sonarr_episode_id)` | `GET episodes?episodeid[]=` | Stand einer Folge |
| `movie_history(radarr_id=None, …)` | `GET movies/history` | Verlauf der Filme, neueste zuerst, auf Wunsch nur ein Film |
| `episode_history(sonarr_episode_id=None, …)` | `GET episodes/history` | Verlauf der Folgen, auf Wunsch nur eine Folge |
| `search_movie(radarr_id, language=None)` | `PATCH movies` (`search-missing`) oder `PATCH movies/subtitles` | Stößt die Suche an: alles Fehlende oder genau eine Sprache |
| `search_series(sonarr_series_id)` | `PATCH series` (`search-missing`) | Stößt die Suche für alle Folgen an |
| `search_episode(sonarr_episode_id, language=None)` | `PATCH episodes/subtitles` | Stößt die Suche für eine Folge an |
| `find_movie_subtitles(radarr_id)` | `GET providers/movies` | Treffer der Anbieter für einen Film, bester zuerst |
| `find_episode_subtitles(sonarr_episode_id)` | `GET providers/episodes` | Treffer der Anbieter für eine Folge |
| `download_movie_subtitle(radarr_id, candidate)` | `POST providers/movies` | Lädt einen Treffer |
| `download_episode_subtitle(sonarr_episode_id, candidate)` | `POST providers/episodes` | Lädt einen Treffer |
| `jobs()` | `GET system/jobs` | Bazarrs Warteschlange: was wartet, läuft und zuletzt endete |
| `languages(only_enabled=True)` | `GET system/languages` | Sprachen, die Bazarr kennt oder eingeschaltet hat |
| `language_profiles()` | `GET system/languages/profiles` | Sprachprofile mit ihren Sprachen und der Grenze („cutoff“) |
| `save_language_profile(draft)` | `GET system/languages/profiles`, dann `POST system/settings` (`languages-profiles`, `languages-enabled`) | Legt ein Sprachprofil an oder ändert das mit demselben Namen, ohne Grenze. Bazarr nimmt immer alle Profile auf einmal und löscht, was fehlt: Der Adapter schickt die anderen unverändert mit und schaltet Sprachen ein, die das Profil braucht. Hat Bazarr es schon so, schickt er nichts (`SavedProfile.changed` ist `False`). Jede Sprache bekommt auch `audio_only_include`, das Bazarr beim Suchen liest und nicht selbst ergänzt. Schreiben und das Lesen der Titelliste dürfen bis zu drei Minuten dauern |
| `set_default_language_profile(profile_id)` | `GET` und `POST system/settings` (`settings-general-movie_default_*`, `serie_default_*`) | Macht das Profil zum Standard für neu angelegte Filme und Serien; `True`, wenn sich etwas geändert hat. Bazarr verlangt die Schalter klein geschrieben („true“) |
| `movie_profiles()`, `series_profiles()` | `GET movies`, `GET series` | Das Sprachprofil jedes Films (nach `radarr_id`) und jeder Serie (nach `sonarr_series_id`) |
| `assign_movie_profile(ids, profile_id)`, `assign_series_profile(ids, profile_id)` | `POST movies`, `POST series` | Legt Filme oder Serien auf ein Sprachprofil (für die Qualitätsregeln, [qualitaet.md](qualitaet.md)) |

Ein Film, eine Serie oder eine Folge, die Bazarr nicht kennt, ist beim Lesen `None`.
Listen kommen seitenweise wie bei Radarr und Sonarr: `page` ab 1, `page_size`, dazu im
Ergebnis `total` und `has_more`. Bazarr selbst zählt Einträge (`start`, `length`), das
rechnet der Adapter um.

Nicht gebaut, weil der Auftrag es nicht verlangt: Untertitel hochladen oder löschen, die
Sperrliste, Synchronisieren und Übersetzen, Listen aller Filme oder Serien (außer dem
Sprachprofil je Titel). Die API von Bazarr kann das alles, es lässt sich bei Bedarf ergänzen.

### Kennungen

Die Datentypen tragen `radarr_id`, `sonarr_series_id` und `sonarr_episode_id`, dazu `imdb_id`
bei Filmen und Serien und `tvdb_id` bei Serien. Eine `tmdb_id` gibt Bazarrs API nicht heraus.
Der Weg zum Titel in Filmarr führt deshalb über Radarr und Sonarr.

### Zähler

Bazarr zählt auf seinem Menü fehlende **Untertitel**: Ein Film, dem Deutsch und Englisch
fehlen, zählt zwei. `counters()` liefert beides:

- `movies_missing`, `episodes_missing`: Filme und Folgen mit mindestens einer Lücke (die Größe
  der beiden Listen).
- `movie_subtitles_missing`, `episode_subtitles_missing`: fehlende Untertitel, je Sprache
  einer (Bazarrs eigene Zahl).
- `providers_with_issues`, `health_issues`: gesperrte Anbieter und Meldungen aus `health()`.
- `radarr_live`, `sonarr_live`: Bazarr erfährt Änderungen sofort von Radarr und Sonarr. Bei
  `False` lernt es neue Dateien erst mit seinem regelmäßigen Abgleich kennen, oder es benutzt
  den Dienst gar nicht.

Titel, die Bazarr ausschließt (nicht beobachtet oder mit einem ausgeschlossenen Tag, je nach
Einstellung dort), stehen weder in den Listen noch in den Zählern.

## Suchen und Laden sind Aufträge

Bazarr 1.6 stellt Suchen und Downloads in eine Warteschlange. Der Aufruf antwortet sofort mit
Erfolg und sagt nichts über das Ergebnis. Was daraus wurde, zeigen `jobs()`
(„No subtitles found“, „1 subtitle(s) downloaded“), der Stand des Titels und der Verlauf. Eine
Verbindung zwischen Auftrag und Job gibt die API nicht her; der Name des Jobs nennt den Titel.

Daraus folgen vier Eigenheiten des Adapters:

- **Unbekannte Titel.** Bazarr nimmt auch den Auftrag für einen Film an, den es nicht kennt,
  und lässt ihn später still scheitern. Der Adapter schaut deshalb vor jedem Auftrag nach und
  lehnt ihn mit `SubtitleRequestRefusedError` ab („Movie not found“).
- **Folgen.** Für „alles, was dieser Folge fehlt“ hat Bazarr keinen Aufruf. Der Adapter liest
  die fehlenden Sprachen der Folge und schickt je Sprache einen Auftrag. Fehlt nichts, schickt
  er keinen.
- **Treffer von Hand.** Ein Treffer aus `find_…_subtitles` trägt ein `handle`. Bazarr hält es
  eine Stunde im Speicher, nach einem Neustart von Bazarr ist es weg. Wer länger wartet, sucht
  noch einmal.
- **Fehlgeschlagene Downloads sieht man nicht.** Auch mit einem abgelaufenen `handle` antwortet
  Bazarr mit Erfolg, und der Job gilt als erledigt. Ob der Untertitel da ist, zeigt nur der
  Stand des Titels oder der Verlauf danach.

Ein Bazarr vor Version 1.6 arbeitet Aufträge noch im Aufruf selbst ab und hat keine
Warteschlange. `jobs()` meldet dort „response is not valid JSON“, weil Bazarr auf einem
unbekannten Pfad seiner API die Weboberfläche ausliefert.

## Zeitlimits

Gewöhnliche Aufrufe haben 30 Sekunden. Die manuelle Suche (`find_…_subtitles`) fragt in Bazarr
alle Anbieter ab, bevor sie antwortet, und dauert viele Sekunden. Für sie und für alle Aufträge
gilt `SEARCH_TIMEOUT`: **180 Sekunden**. Wer die manuelle Suche aus der Oberfläche oder aus
Hermes aufruft, sollte sie deshalb nicht in einer gewöhnlichen Anfrage abwarten, sondern als
Job laufen lassen.

## Fehler

| Fehler | Wann |
| --- | --- |
| `IntegrationUnavailableError` | Bazarr nicht erreichbar, Zeitlimit, HTTP 5xx ohne Begründung |
| `IntegrationAuthError` | API-Key falsch oder leer (HTTP 401) |
| `IntegrationResponseError` | Antwort ist kein JSON oder hat eine unerwartete Form. Das Log nennt das Feld, nie den Inhalt |
| `SubtitleRequestRefusedError` | Bazarr hat die Anfrage verstanden und sagt, warum es sie nicht ausführt. `reason` ist sein Satz |

Bazarr begründet eine Ablehnung mit einem Satz im Rumpf, oft mit HTTP 500: „Movie file not
found. Path mapping issue?“, „All providers are throttled“, „Movie not found“ (404). Ohne
Übersetzung sähe das wie ein Ausfall aus. Der Adapter liest den Satz und wirft
`SubtitleRequestRefusedError` (eine Unterart von `IntegrationResponseError`) mit `reason` und
`status_code`. Die Meldung lautet dann zum Beispiel `Bazarr: Movie file not found. Path mapping
issue? (HTTP 500)`. Der Satz wird auf 200 Zeichen gekürzt, und bekannte Zugangsdaten werden
darin unkenntlich gemacht. Ein echter Absturz von Bazarr (HTTP 500 ohne solchen Satz) bleibt
`IntegrationUnavailableError`.

Technisch hängt dafür ein Antwort-Hook am HTTP-Client des Adapters. Er läuft, bevor
`integrations/http.py` die Antwort nach ihrem Status beurteilt. Der gemeinsame Parameter
`refusal_message` des HTTP-Helfers (FP-02.7, #110) passt hier nicht: Er gilt nur für HTTP 4xx,
Bazarr begründet aber mit HTTP 500 und braucht einen eigenen Fehlertyp.

## Anbieter

`providers()` nennt je eingeschaltetem Anbieter `ok`, bei einer Sperre den Grund in Bazarrs
Wort (`TooManyRequests`, `DownloadLimitExceeded`, `AuthenticationError`, `ConfigurationError`
und weitere) und `blocked_until`. Bazarr sagt über die API nur „in 12 hours“. Der Adapter
rechnet das auf die Uhrzeit um. Das ist eine Schätzung: Bazarr rundet, bei Stunden also um bis
zu eine halbe Stunde. Versteht der Adapter die Angabe nicht, bleibt `blocked_until` leer.

`reset_providers()` hebt die Sperren **aller** Anbieter auf. Einzeln geht es bei Bazarr nicht.

## Verlauf

- `action` trägt Bazarrs eigene Wörter: `download` (von Bazarr selbst gefunden), `manual` (ein
  von Hand gewählter Treffer), `upgrade`, `upload`, `delete`, `sync`, `translated`,
  `extracted`.
- `provider` nennt den Anbieter, bei einer hochgeladenen Datei steht dort `manual`.
- `score` ist die Bewertung als Anteil zwischen 0 und 1.
- **Zeiten.** Bazarr liefert im Verlauf die Ortszeit seines Hosts ohne Zeitzone. Der Adapter
  holt die Zone einmal aus `system/status` und rechnet nach UTC um. Nennt Bazarr keine Zone
  oder eine, die Filmarr nicht kennt, liest der Adapter die Zeiten als UTC und schreibt eine
  Warnung ins Log.
- **Verlauf eines Titels.** Mit Filter meldet Bazarr als Gesamtzahl weiter die Größe des ganzen
  Verlaufs. Der Adapter liest den Verlauf eines Films oder einer Folge deshalb ganz und
  blättert selbst. Einen Filter nach Serie hat Bazarr nicht.

## Womit geprüft wurde

Bazarr hat keine gepflegte API-Dokumentation. Maßgeblich war der Quelltext von **Bazarr 1.6.2**
(Ordner `bazarr/api/`), dazu eine echte Instanz dieser Version (Image von linuxserver.io) mit
einer kleinen Testbibliothek. Gegen sie liefen alle Methoden des Adapters wirklich: lesen,
Suche anstoßen für Film, Serie und Folge, manuelle Suche, Treffer laden, Verlauf, Sperren
aufheben. Online-Anbieter gab es dort nicht, die Treffer kamen aus den eingebetteten Spuren der
Testdateien.

Die Antworten dieser Instanz liegen bereinigt unter
`backend/tests/integrations/subtitles/fixtures/`. Einzelne Einträge, die dort nicht entstehen
konnten (ein laufender Job, der Treffer eines Online-Anbieters, Health-Meldungen, ein Profil
mit Grenze), sind nach dem Quelltext ergänzt. In den Tests spielt `FakeBazarr` Bazarr mit
`httpx.MockTransport` nach, einschließlich seiner Eigenheiten (Filter, Gesamtzahl des
Verlaufs, Weboberfläche auf unbekannten Pfaden).

## Für den Probebetrieb offen

- **Andere Versionen.** Geprüft ist 1.6.2. Eine ältere Version kennt `jobs()`
  nicht und arbeitet Suchen im Aufruf ab; der Rest sollte gleich sein, ist aber ungeprüft.
- `status()`, Zähler, fehlende Untertitel und der Stand einzelner Titel gegen sein Bazarr mit
  der echten Bibliothek, auch die Dauer von `episodes()` bei einer langen Serie.
- **Echte Anbieter.** Dauer der manuellen Suche (reichen 180 Sekunden?), Treffer mit
  Bewertung, Release-Namen und Link, und ob ein geladener Treffer danach im Stand und im
  Verlauf steht.
- **Gesperrte Anbieter** mit echten Gründen, und ob `blocked_until` zu dem passt, was Bazarr
  auf seiner Seite System → Providers zeigt.
- **Zeiten im Verlauf.** Das Format hängt vom System ab, auf dem Bazarr läuft. Geprüft ist das
  Image von linuxserver.io. Weicht es ab, meldet der Adapter „unexpected time in the history“.
- **Pfadzuordnung.** Sieht Bazarr die Dateien nicht, lehnt es die Suche mit „Movie file not
  found. Path mapping issue?“ ab. Kommt diese Meldung in Filmarr verständlich an?
- **Live-Verbindung** (`radarr_live`, `sonarr_live`) mit echtem Radarr und Sonarr. Im
  Sandkasten gab es keine.
- **Health-Meldungen** mit echten Ursachen. Die Form ist aus dem Quelltext, gesehen wurde nur
  die Meldung zu fehlenden Sprachprofilen.
- **Eingebettete Spuren.** Mit Bazarrs Einstellung, nur gewünschte eingebettete Sprachen zu
  zeigen, blendet Bazarr die übrigen aus. Dann fehlen sie auch in Filmarr.
- **Besondere Sprachkürzel.** Bazarr benutzt eigene Kürzel wie `pb` (brasilianisches
  Portugiesisch). Ob ein Treffer der manuellen Suche dasselbe Kürzel trägt, ist ungeprüft. Für
  Deutsch und Englisch spielt es keine Rolle.
