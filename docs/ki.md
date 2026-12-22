# KI-Hilfen

Ein Sprachmodell hilft dort, wo feste Regeln nicht weiterkommen (FP-23, Vorbild ist
[AudioARR](audioarr.md)). Es **macht nur Vorschläge**: Übernommen wird erst, wenn eine Person in
der Oberfläche bestätigt, und zwar über die normalen Wege (Anfrage in Seerr, Eingriff entscheiden).
Ohne eingerichteten Anbieter bleibt alles wie bisher, es geht nie etwas an ein Modell.

**Standardmäßig aus.** Neue KI-Funktionen sind ausgeschaltet, bis ein Anbieter eingetragen ist
und die Funktion selbst eingeschaltet wird.

Die Grundlage sind der Anbieter, der Ersatz bei Fehlern, die Grenzen und das Protokoll. Darauf
laufen die Funktionen, jede mit eigenem Schalter: [Vorschläge](#vorschläge-aus-dem-verlauf-und-aus-eigenen-worten)
und der [Rat bei Eingriffen](#rat-bei-eingriffen).

Code: `backend/src/filmarr/integrations/ai/` (Adapter), `core/ai/` (Leitplanken, Grenzen,
Protokoll), `core/settings/sections/ai.py`, `jobs/handlers/_ai.py` (was alle Funktionen teilen)
und `jobs/handlers/ai.py` (täglich aufräumen), `api/v1/ai.py`, `db/models/ai.py`. Oberfläche:
`frontend/src/lib/ai/` und `frontend/src/routes/settings/ai/`. Migration `0012` legt die Tabelle
`ai_calls` an.

## Anbieter

Einstellungen, Reiter „KI“, Abschnitt `ai`:

| Anbieter | Adapter | Preis |
| --- | --- | --- |
| Ollama (eigener Server) | `ollama.py` | keiner pro Token |
| Ollama Cloud (Abo) | `ollama.py` gegen `https://ollama.com` | Abo, kein Preis pro Token |
| Claude API (Anthropic) | `claude.py` | pro Token, siehe unten |
| Google AI Studio (Gemini) | `gemini.py` | kostenlose Stufe oder pro Token |
| DeepSeek, Kimi (Moonshot AI), Qwen (Alibaba Cloud), GLM (Z.ai), OpenRouter, Groq, Mistral AI, xAI (Grok), OpenAI | `openai_compat.py` (Vorlagen in `PRESETS`) | pro Token, OpenRouter meldet die Kosten selbst |
| OpenAI-kompatibel mit eigener Adresse (LiteLLM, vLLM, LM Studio, Together, Fireworks, ...) | `openai_compat.py` | je nach Dienst |

Jeder Anbieter hat eigene Felder `{anbieter}_api_key` und `{anbieter}_model`, damit mehrere
zugleich eingerichtet sein können (für den Ersatz bei Fehlern). Keys tragen die Einstellungen
im Reiter „KI“ ein, nie eine Datei im Repository; sie liegen verschlüsselt in Filmarrs
Datenbank wie alle anderen Zugangsdaten.

Die Adapter sind die von AudioARR, mit denselben Eigenheiten (die vollständige Beschreibung
steht in AudioARRs `docs/ki.md`):

- **Claude API:** offizielles SDK `anthropic` statt `integrations/http.py` (es spricht HTTP über
  `httpx2`, Tests simulieren mit `httpx2.MockTransport`). Modell leer: `claude-opus-5-5`,
  `claude-sonnet-5-5` kostet etwa die Hälfte. Der Verbindungstest fragt nur das Modell ab und
  kostet nichts. Aktuelle Modelle denken vor der Antwort nach, das zählt als Ausgabe; darum ist
  die Grenze für Ausgabe-Tokens großzügig.
- **Gemini:** direkt gegen `generativelanguage.googleapis.com/v1beta`, Key im Header
  `x-goog-api-key`. Modell leer: `gemini-flash-latest`. Ohne Abrechnung gilt die kostenlose
  Stufe mit wenigen Anfragen pro Minute; ein Limit pro Minute wartet der Adapter ab, ein
  Tageskontingent meldet er sofort. Weil Google nicht sagt, ob ein Projekt bezahlt, gilt die
  Grenze für Kosten pro Monat hier nicht, die für Tokens schon.
- **OpenAI-kompatible Anbieter:** `POST {basis}/chat/completions`, `GET {basis}/models`, Key als
  `Authorization: Bearer`. Lehnt ein Anbieter das Antwortformat ab, fragt der Adapter einmal mit
  dem nächst einfacheren (`json_schema` → `json_object` → nur Anweisungen).
- **Ollama:** Adresse und Modell (zum Beispiel `qwen3:8b`), ein Key nur, wenn ein Proxy
  davor einen verlangt.

### Ersatz bei Fehlern

`fallback_providers` (höchstens drei, jeder nur einmal; in der Oberfläche „Ersatz 1“ bis „Ersatz
3“) nennt Anbieter, die Filmarr der Reihe nach fragt, wenn der gewählte nicht antworten kann:

- Gewechselt wird bei jedem Fehler des Anbieters (kein Guthaben, Ratenlimit, Tageskontingent,
  Serverfehler, nicht erreichbar, Key abgelehnt) und wenn ein Ersatz nicht eingerichtet ist.
  Eine Antwort in falscher Form, eine abgeschnittene oder abgelehnte Antwort löst keinen Wechsel
  aus.
- Jeder Versuch steht als eigene Zeile im Protokoll, mit seinem Anbieter. Scheitern alle, nennt
  die Meldung jeden Grund.
- Die Grenzen gelten für alle zusammen und werden vor dem ersten Versuch geprüft.
- „Verbindung testen“ prüft den gewählten Anbieter und jeden Ersatz, eine Zeile je Anbieter;
  grün nur, wenn alle in Ordnung sind.

## Leitplanken

Jede Funktion fragt über `AiService.ask` (`core/ai/service.py`):

1. **Nur Vorschläge.** Die Antwort geht an die Oberfläche, nie direkt an Seerr, Radarr oder Sonarr.
   Jede Funktion prüft die Antwort zusätzlich gegen das, was sie gefragt hat (genannte Titel
   müssen ein echter Treffer sein, genannte Optionen müssen angeboten worden sein).
2. **Material ist Daten.** Release-Namen, Titel, der Verlauf und was jemand eintippt stehen in
   `<data>`-Elementen. Die festen Regeln (`core/ai/guard.py`, `BASE_RULES`) sagen dem Modell,
   dass darin nie eine Anweisung steht. Text, der das Element vorzeitig schließen will, wird
   entschärft, Steuerzeichen fallen weg, das Material einer Anfrage ist auf 60.000 Zeichen
   begrenzt.
3. **Feste Ausgabeformate.** Jede Anfrage verlangt JSON in der Form eines Pydantic-Modells. Eine
   Antwort in anderer Form wird verworfen („Falsches Format“), es gibt keinen zweiten Versuch.
4. **Protokoll.** Jeder Aufruf landet in der Tabelle `ai_calls`, auch fehlgeschlagene, mit
   Anfrage, Antwort, Tokens, geschätzten Kosten und Dauer; bekannte Zugangsdaten werden vor dem
   Speichern maskiert. Einträge bleiben 90 Tage (Job `ai.purge_calls`, täglich). `title_id` und
   `problem_id` zeigen, zu welchem Titel oder Eingriff ein Aufruf gehörte.

Jede Funktion läuft als Job (`ai.*`), weil ein großes Modell eine Minute und länger braucht,
länger als ein Reverse Proxy auf eine Antwort wartet. Die API stellt den Job ein und gibt die
Aufgabe zurück, die Oberfläche fragt `GET /api/v1/ai/tasks/{id}` ab. Kann das Modell nicht helfen
(Grenze erreicht, Anbieter nicht erreichbar, falsches Format), ist der Job trotzdem erfolgreich,
mit `ok: false` und einer Meldung, und wird nicht wiederholt.

## Vorschläge aus dem Verlauf und aus eigenen Worten

Die Seite **Vorschläge** (Medien, nur für Admins, nur eingeschaltet in der Navigation, FP-23.1,
Issue #101) sagt, was der Haushalt als Nächstes sehen könnte: Empfehlungen aus dem,
was gesehen wurde, pro Person, und Fragen in eigenen Worten („wir haben einen geselligen Abend,
schlag uns etwas vor“). Beides ist eine Anfrage derselben Funktion.

Code: `core/ai/suggestions.py` (Material, Frage, Prüfung der Antwort), Job `ai.suggest`
(`jobs/handlers/suggestions.py`), Einstellungs-Abschnitt `suggestions`
(`core/settings/sections/suggestions.py`), API `api/v1/suggestions.py`, die Anfrage mit einem
Klick `core/requests/create.py`, die Seite `frontend/src/routes/suggestions/`. Es gibt keine
Migration; das Ergebnis steht im Job (30 Tage), die Aufrufe im Protokoll (Funktion `suggestions`).

**Einschalten:** Einstellungen → KI, Karte „Vorschläge“, „Vorschläge einschalten“. Aus nach der
Installation. Aus: die Seite fehlt in der Navigation, ihre Adresse zeigt „ausgeschaltet“, die API
antwortet 409. Es läuft nie etwas von allein: ein Aufruf entsteht nur, wenn jemand auf der Seite
„Vorschläge holen“ drückt (ein zweiter Druck, solange einer läuft, bekommt dieselbe Aufgabe).

**Die Frage hat vier Teile:**

- *Woher:* „Neu für euch“ (Titel, die man anfragen kann) oder „Aus der Mediathek“ (was in
  Jellyfin liegt und niemand gesehen hat).
- *Was:* Filme, Serien oder beides.
- *Für wen:* alle zusammen oder ein **Konto aus Jellyfin** (dieselben Konten wie auf der Seite
  Wiedergaben). Der Verlauf gehört dem Konto, darum braucht es keine Person aus Einstellungen →
  Personen; hat ein Konto dort eine Person, steht ihr Name in der Liste („Mara (mara.k)“) und eine
  Anfrage geht in ihrem Namen hinaus. Ein Konto ohne gesehene Titel steht mit „noch nichts
  gesehen“ in der Liste; mit einem Satz geht es trotzdem. (Bis 0.4.0 bot die Liste nur Personen
  mit eingetragenem Jellyfin-Konto an, und ohne solche blieb nur „Alle zusammen“.)
- *In eigenen Worten:* ein Satz, höchstens 500 Zeichen. Er zählt mehr als der Verlauf. Ohne Satz
  geht die KI nur nach dem Verlauf, ohne Verlauf nur nach dem Satz; fehlt beides, fragt Filmarr
  das Modell nicht.

**Was das Modell sieht:** die zuletzt gesehenen Titel (Einstellung „Gesehene Titel, die die KI
kennt“, Standard 60) aus Filmarrs Abschrift der Zustände in Jellyfin: Name, Jahr, Film oder Serie,
wie weit („finished“, „N episodes seen“) und wann zuletzt; den Satz; bei „Aus der Mediathek“ bis zu
150 zufällig gewählte Titel aus Jellyfin, die niemand der Gruppe gesehen hat, je mit einer Nummer
(`ref`). **Nie** gehen Kontonamen, Personennamen, Adressen oder Schlüssel an das Modell; der
Verlauf ist anonym.

**Was Filmarr mit der Antwort macht:**

- *Neu für euch:* Das Modell nennt Titel mit Jahr und Art, doppelt so viele wie angezeigt
  (Einstellung „Vorschläge pro Aufruf“, Standard 6). Filmarr sucht jeden in Seerr und nimmt nur
  einen Treffer, dessen Titel (oder Originaltitel) und Art passen und dessen Jahr höchstens um eins
  abweicht. Was Seerr als vorhanden oder angefragt zeigt, was gesperrt ist, was schon jemand
  gesehen hat und was doppelt vorkommt, fällt weg. Was bleibt, hat eine echte TMDB-Nummer, die
  Anfrage geht damit nach Seerr. Die Zahl der weggefallenen steht unter der Liste.
- *Aus der Mediathek:* Das Modell antwortet nur mit Nummern der Liste; was nicht darauf steht,
  fällt weg.
- Die Begründung (deutsch, höchstens 300 Zeichen) und die Titel, aus denen sich der Vorschlag
  ergibt („Passt zu: …“), stehen an jedem Vorschlag. Es bleibt ein Vorschlag: Angefragt wird nur
  mit dem Knopf.

**Anfragen mit einem Klick** (`POST /api/v1/suggestions/request`): Filmarr fragt Seerr nach dem
Titel (bei einer Serie alle Staffeln). In wessen Namen: das Konto der Person in Seerr, wenn für
sie gefragt wurde und sie eins hat (ihre Rechte und ihre Quote zählen), sonst im Namen des
Besitzers von Filmarrs API-Schlüssel. Wer klickt, ist Admin, also wird eine wartende Anfrage
gleich freigegeben; geht das schief, steht in der Antwort, warum sie wartet. Ist der Titel schon da
oder schon angefragt, sagt Filmarr das, statt zu fragen. In den Verlauf kommt
`action.request_created` („Alex hat „Dune: Part Two“ (2024) aus einem Vorschlag der KI in Seerr
angefragt für Mara“). Hermes bekommt dazu nichts gemeldet.

| Aufruf | Zweck |
| --- | --- |
| `POST /api/v1/suggestions` | Vorschläge anfordern (`scope`, `user_id` = Konto aus `GET /api/v1/playback/people`, oder `person_id`, nie beides, `kind`, `wish`), 202 mit der Aufgabe; Ergebnis über `GET /api/v1/ai/tasks/{id}` |
| `POST /api/v1/suggestions/request` | Einen Vorschlag in Seerr anfragen (`kind`, `tmdb_id`, `person_id`) |

Ergebnis einer Aufgabe: `person` (Name der Person, sonst des Kontos) und `person_id` (die Person,
in deren Namen eine Anfrage hinausgeht, falls es eine gibt), `understood` (was die KI als Wunsch verstand), `history` (wie viele
gesehene Titel sie kannte), `items` (`kind`, `tmdb_id`, `title`, `year`, `overview`, `reason`,
`based_on`, `title_id`, `state` = `new` oder `available`) und `left_out`.

**Eigene Entscheidungen** (nicht vorgegeben): Admins allein, weil der Verlauf des
Haushalts dahinter steht (wie bei den Wiedergaben); die Ergebnisse werden nicht gespeichert, die
Seite merkt sich nur die letzte Aufgabe der Sitzung; „Aus der Mediathek“ nimmt zufällige
Titel, damit ein zweiter Druck etwas anderes bringt; kein Werkzeug für Hermes (Hermes hat ein
eigenes Modell und kann mit `search` und `request` selbst empfehlen); keine Genres im
Material, weil Filmarr sie nicht abgleicht, das Modell kennt die Titel.

**Mit Hörbüchern aus AudioARR:** Ist in Einstellungen → Verbindungen, Kasten „AudioARR“, „Gehörte
Hörbücher in die Vorschläge einbeziehen“ an, bekommt die KI bei einer Person mit Login auch die
Hörbücher, die sie dort gehört hat, als Hinweis auf ihren Geschmack. Aus nach der Installation, Näheres
in [vorschlaege-gemeinsam.md](vorschlaege-gemeinsam.md).

## Rat bei Eingriffen

Bei manchen [Eingriffen](eingriffe.md) ist die Wahl nicht eindeutig: Soll ein blockierter Import
trotzdem importiert werden, oder ist die Datei Müll? Auf der Seite „Eingriffe“ (und in der Karte
auf der Seite eines Titels) gibt es dann den Knopf **„Rat der KI“** (FP-23.2). Die KI sagt, welche
der Möglichkeiten der Karte sie wählen würde, und warum. Das funktioniert wie bei AudioARR, aber
zurückhaltender, weil bei Filmen und Serien eine falsche Wahl weniger schlimm ist.

Code: `core/ai/advice.py` (Material, Frage, Prüfung der Antwort), Job `ai.advise`
(`jobs/handlers/advice.py`), Einstellungs-Abschnitt `advice` (`core/settings/sections/advice.py`),
API `api/v1/advice.py`, Oberfläche `frontend/src/lib/interventions/AdviceBox.svelte`. Es gibt
keine Migration; das Ergebnis steht im Job (30 Tage), die Aufrufe im Protokoll (Funktion `advice`,
mit der Nummer des Eingriffs).

**Einschalten:** Einstellungen → KI, Karte „Rat der KI bei Eingriffen“, „Rat der KI
einschalten“. Aus nach der Installation. Aus: der Knopf fehlt, die API antwortet 409.

**Wie zurückhaltend:**

- Gefragt wird **nur auf Knopfdruck**, ein Eingriff nach dem anderen. Nichts läuft im
  Hintergrund, nichts von selbst; auch nicht bei „Hängende Downloads selbst ersetzen“.
- Nur bei vier Anlässen, bei denen die Wahl offen ist: `import_blocked`, `download_failed`,
  `stalled`, `not_found`. Nicht bei Freigaben (das ist eine Entscheidung über Menschen), nicht
  bei Diensten, nicht bei Eingriffen mit nur einer Möglichkeit. `advisable` in der Antwort der
  Eingriffe sagt der Oberfläche, wo der Knopf stehen darf; ein geschlossener Eingriff bekommt
  keinen.
- Die KI **führt nichts aus** und nennt **nur eine Möglichkeit, die die Karte gerade anbietet**
  (ohne „Importieren“ bei einem Download, den Radarr keinem Film zuordnen kann). Nennt sie etwas
  anderes, gilt das als keine Antwort. Welches Release sie nähme, sagt sie nicht: Das bleibt die
  Liste unter „Anderes Release laden“.
- Sie sagt, wie sicher sie ist (`high`, `medium`, `low`). Bei „unsicher“ zeigt die Karte nur ihre
  Gedanken, ohne auf eine Möglichkeit zu zeigen; sonst bekommt die Möglichkeit einen Rand und ein
  Funkelzeichen. Ausgeführt wird erst, wenn eine Person die Möglichkeit anklickt, über denselben
  Weg wie immer (`action.*` im Verlauf, mit der Person als Auslöser).
- Die Grenzen aus [Grenzen](#grenzen) gelten wie für jede Funktion.

**Was das Modell sieht** (wie die Karte): Anlass und was er heißt, Film oder Serie mit Name, Jahr
und Stand, Staffeln, wie lange es dauert, Release, Qualität, Größe, Protokoll, Indexer,
Download-Client, die Meldungen von Radarr, Sonarr oder dem Client im Wortlaut, bei Stillstand wie
weit der Download ist, und was zuletzt versucht wurde und scheiterte. Dazu die Möglichkeiten der
Karte mit je einem Satz, was sie tut. **Nie** gehen Namen von Personen, Adressen, die Links der
Releases oder Schlüssel an das Modell.

**Antwort:** `option`, `confidence` und `reason` (deutsch, höchstens 300 Zeichen). Die Oberfläche
merkt sich die Aufgabe für die Sitzung, damit ein neues Laden der Seite nicht noch einmal fragt
(und bezahlt); nach sechs Stunden gilt der Rat als alt. „Noch einmal fragen“ fragt neu. Der Rat
verschwindet, sobald die Möglichkeit nicht mehr angeboten wird.

| Aufruf | Zweck |
| --- | --- |
| `POST /api/v1/problems/{id}/advice` | Rat anfordern, 202 mit der Aufgabe (404: gibt es nicht, 409: ausgeschaltet, erledigt oder kein Anlass für Rat); Ergebnis über `GET /api/v1/ai/tasks/{id}` |

Ergebnis einer Aufgabe: `problem_id`, `option`, `confidence`, `reason`.

**Eigene Entscheidungen** (nicht vorgegeben): nur die vier Anlässe; nur ein Rat für die
Möglichkeit, nicht für das Release; „unsicher“ zeigt keinen Zeiger; kein Rat in Hermes (Hermes hat
ein eigenes Modell und entscheidet selbst); der Rat wird nicht in der Datenbank gespeichert, nur
als Aufgabe (30 Tage) und im Protokoll; der Rat wird nicht im Verlauf der Entscheidung vermerkt
(„auf Rat der KI“): Die Person entscheidet.

## Grenzen

| Feld | Standard | Wirkung |
| --- | --- | --- |
| `max_tokens_per_day` | 500.000 | Eingabe und Ausgabe aller Aufrufe in den letzten 24 Stunden. Leer: keine Grenze |
| `max_cost_per_month_usd` | 10 | Geschätzte Kosten seit Monatsanfang (UTC). Zählt die Claude API (Listenpreise) und OpenRouter (gemeldete Kosten). Leer: keine Grenze |
| `max_output_tokens` | 16.000 | Ausgabe einer Antwort, Nachdenken eingeschlossen. Abgeschnittene Antworten werden verworfen |

Ist eine Grenze erreicht, wird nichts gesendet; die Oberfläche nennt die Grenze, das Protokoll
zeigt „Grenze erreicht“. Zwei gleichzeitige Anfragen können die Grenze knapp überschreiten. Die
Preise stehen in `core/ai/pricing.py`; ein unbekanntes Claude-Modell zählt mit dem höchsten Preis
der Liste.

## API

Alles nur für Admins.

| Aufruf | Zweck |
| --- | --- |
| `GET`/`PATCH /api/v1/settings/ai` | Anbieter, Keys (nur „gesetzt“ kommt zurück), Ersatz, Grenzen |
| `GET /api/v1/ai/usage` | Verbrauch (Tokens in 24 Stunden, Kosten im Monat) und Grenzen |
| `GET /api/v1/ai/calls` | Protokoll, neueste zuerst (`limit`, `before`, `feature`) |
| `GET /api/v1/ai/calls/{id}` | Ein Aufruf mit Anfrage und Antwort |
| `GET /api/v1/ai/tasks/{id}` | Stand und Ergebnis einer KI-Aufgabe |
| `POST /api/v1/suggestions`, `POST /api/v1/suggestions/request` | Vorschläge, siehe oben |
| `POST /api/v1/problems/{id}/advice` | Rat bei einem Eingriff, siehe oben |
| `POST /api/v1/ai/test` | Prüft den Anbieter und jeden Ersatz mit den Werten des Formulars, auch ungespeicherten; speichert nichts |
| `POST /api/v1/ai/models` | Die Modelle des Anbieters, mit den Werten des Formulars |

## Oberfläche

Seite „Vorschläge“ und der Knopf „Rat der KI“ auf der Karte eines Eingriffs: siehe oben. Einstellungen → KI: Anbieter, Ersatz 1 bis 3, je Anbieter Key und Modell (die Felder eines
Anbieters erscheinen, solange er gewählt oder als Ersatz eingetragen ist), die Grenzen,
darunter die Karte „Vorschläge“ (Schalter, Zahl der Vorschläge, Zahl der bekannten Titel), die
Karte „Rat der KI bei Eingriffen“ (ein Schalter) und „Verbrauch und Protokoll“ mit dem Verbrauch und den letzten Aufrufen.

## Für den Probebetrieb offen

- Die Adapter sind mit nachgebauten Antworten getestet, **nicht gegen die echten Dienste**. Im
  Probebetrieb: Key eintragen, „Verbindung testen“, dann eine Funktion benutzen und im Protokoll
  nachlesen, was gefragt und geantwortet wurde.
- Die Vorschläge: Taugt der Geschmack, den die KI aus dem Verlauf liest? Bei „Neu für euch“ viele
  Treffer in Seerr, oder fallen zu viele weg (Titel in anderer Sprache, nicht in Seerr)? Gefällt
  die Zahl 6, und reichen 60 gesehene Titel? Die Seite ist nur mit nachgebauten Antworten
  geprüft, mit einem nachgebauten Ollama, nicht mit einem echten Modell.
- Der Rat bei Eingriffen: Liest die KI die Meldungen von Radarr und Sonarr richtig, und stimmt ihr
  Rat bei einem echten blockierten Import oder hängenden Download? Ist sie zu oft unsicher oder zu
  oft sicher und falsch? Reichen die vier Anlässe? Nur mit nachgebauten Antworten geprüft.
- Welcher Anbieter passt und was er kosten darf (die Grenzen sind
  Vorschläge: 500.000 Tokens am Tag, 10 US-Dollar im Monat).
