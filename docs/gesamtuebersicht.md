# Gesamtübersicht: Filmarr und AudioARR auf einer Seite

Die Gesamtübersicht zeigt in drei Spalten, was in **beiden** Apps gerade wichtig ist:

| Spalte | Was darin steht | Reihenfolge |
| --- | --- | --- |
| **Hängt** | Was auf eine Entscheidung oder einen Eingriff wartet: in Filmarr die offenen [Eingriffe](eingriffe.md), in AudioARR Wünsche, die auf Freigabe oder einen Eingriff warten, fehlgeschlagene Wünsche und gemeldete Probleme | was am längsten wartet, zuerst |
| **Lädt** | Was gerade geladen, importiert oder umgewandelt wird und nicht hängt (in Filmarr: kein offener Eingriff dazu, sonst steht der Titel in „Hängt“ und nicht doppelt hier), mit Fortschrittsbalken | wer am weitesten ist, zuerst |
| **Neu** | Was in den letzten Tagen dazukam: Filme und Serien, die in Jellyfin angekommen sind, Bücher, die in der Bibliothek stehen | das Neueste zuerst |

Jede Zeile sagt, was es ist (Buch, Film, Serie), wie es heißt, in einem Satz warum es hängt,
aus welcher App es kommt und seit wann. Ein Klick führt in die App, aus der die Zeile kommt:
eine Zeile von AudioARR öffnet AudioARR in einem neuen Tab. Pro Spalte stehen höchstens zwölf
Zeilen; darunter steht, wie viele weitere es gibt.

Die Seite gibt es in **beiden** Apps und zeigt dasselbe. Sie ist **aus**, solange man sie nicht
einschaltet, und nur für Admins.

## Einschalten

1. Beide Apps kennen einander: in Filmarr unter Einstellungen → Verbindungen den Kasten
   „AudioARR“ ausfüllen ([audioarr.md](audioarr.md)), in AudioARR den Kasten „Filmarr“
   ([docs/filmarr.md](https://github.com/Opa3/AudioARR/blob/main/docs/filmarr.md)). Jede App
   braucht den API-Key der anderen.
2. Unter Einstellungen → Verbindungen, ganz unten, den Kasten „Gesamtübersicht“: **Gesamtübersicht
   anzeigen** einschalten und speichern. Der Eintrag „Gesamtübersicht“ erscheint sofort in der
   Seitenleiste, ohne die Seite neu zu laden.
3. **Neu: Tage** legt fest, wie weit „Neu“ zurückreicht (7, erlaubt 1 bis 60).

Der Schalter gilt für die App, in der er steht: In Filmarr eingeschaltet heißt nicht, dass die
Seite auch in AudioARR da ist. Das Lesen des Feeds (unten) hängt nicht vom Schalter ab: Filmarr
beantwortet AudioARR auch dann, wenn die eigene Seite aus ist.

Fehlt AudioARR (nicht eingerichtet, nicht erreichbar, falscher Key, zu alte Version), zeigt die
Seite trotzdem Filmarrs Teil und darüber einen Hinweis, was fehlt und was zu tun ist.

## Der Feed zwischen den Apps

Beide Apps beantworten `GET /api/v1/dashboard/feed?lang=de|en&days=N`, wie alle Routen nur für
Admins und mit dem API-Key (`X-Api-Key`). `lang` ist die Sprache der Sätze in `text`, `days` die
Länge von „Neu“. Die Seite liest den Feed der anderen App bei jedem Aufruf, mit acht Sekunden
Geduld; eine Minute später, beim nächsten Laden der Seite, versucht sie es erneut.

```json
{
  "app": "filmarr",
  "version": "0.11.0",
  "stuck": { "total": 3, "items": [ … ] },
  "loading": { "total": 1, "items": [ … ] },
  "recent": { "total": 12, "items": [ … ] }
}
```

Ein Eintrag (`FeedItem`):

| Feld | Inhalt |
| --- | --- |
| `id` | eindeutig in der Spalte, etwa `problem:12` |
| `media` | `book`, `movie`, `series` oder `null` (ein Dienst) |
| `kind` | Code, den die Seite mit einem kurzen Wort beschriftet: `approval`, `import_blocked`, `download_failed`, `stalled`, `not_found`, `request_failed`, `not_in_jellyfin`, `subtitles_missing`, `report`, `service` (Filmarr); `attention`, `failed`, `report`, `pending`, `searching`, `downloading`, `importing`, `converting` (AudioARR). Ein unbekannter Code erscheint, wie er ist. |
| `title`, `subtitle` | Name; Autor eines Buchs oder Jahr eines Films |
| `text` | ein Satz in der gewünschten Sprache, oder `null` |
| `progress` | 0 bis 1, solange es lädt |
| `at` | seit wann es wartet oder lädt, wann es ankam |
| `path` | wo es in der App steht, mit genau einem Schrägstrich am Anfang (`/titles/4`); die Seite hängt die Adresse der App davor, ein anderer Anfang wird als ungültig abgelehnt |

Ein neues Feld bekommt immer einen Vorgabewert, damit eine ältere Version der anderen App den
Feed weiter versteht.

Der Feed der anderen App wird gelesen, nicht blind geglaubt: Texte werden gekürzt (Titel 300,
Satz 600, `id` und `kind` 120 Zeichen), `progress` liegt zwischen 0 und 1, eine Zeit ohne Zone
gilt als UTC, eine Zeit vor 1970 oder ab 2100 macht den Feed ungültig; eine Spalte darf höchstens
100 Einträge haben. Eine `id`, die zweimal vorkommt, zählt einmal. Das Ganze darf zehn Sekunden
dauern. Kommt etwas, das sich nicht lesen oder zusammenlegen lässt, zeigt die Seite Filmarrs
eigenen Teil und den Zustand `invalid`, nie einen Fehler.

Die Seite selbst ist `GET /api/v1/dashboard?lang=…`: der eigene Feed und der der anderen App,
zusammengelegt (`enabled`, `new_days`, die drei Spalten mit `total` und `items`, `other` mit dem
Stand der anderen App: `ok`, `not_set_up`, `unreachable`, `refused`, `outdated`, `invalid`).
Ist die Seite aus, ist die Antwort leer und fragt die andere App nicht.

## Für andere Bereiche

- Abschnitt der Einstellungen `dashboard`: `enabled` (aus), `new_days` (7, 1 bis 60).
- Backend: `filmarr/core/dashboard/feed.py` (Modelle des Feeds, `build_feed`),
  `filmarr/core/dashboard/merge.py` (die Seite), `filmarr/api/v1/dashboard.py`. Neue Arten von
  Zeilen kommen in `build_feed`; ihr `kind` braucht dann einen Text `dashboard.kind.<code>` in
  `frontend/src/lib/i18n/messages/dashboard.de.ts` und `.en.ts`.
- Oberfläche: `frontend/src/routes/dashboard/+page.svelte`, die Zeile in
  `frontend/src/lib/dashboard/ItemRow.svelte`. Der Eintrag in der Seitenleiste hat `shown`
  ([oberflaeche.md](oberflaeche.md)): er erscheint nur, solange der Schalter an ist
  (`frontend/src/lib/dashboard/switch.svelte.ts`).
- Tests: `backend/tests/companion/test_dashboard.py` (der Feed, das Zusammenlegen, die Seite mit
  einer gespielten AudioARR, jeder Zustand der anderen App).

## Von Claude gewählt

Vorgegeben war nur „auf beiden einschaltbar, Standard aus“. Der Rest ist änderbar:

- Die Seite ist nur für Admins; Leser sehen sie nicht (sie zeigt auch Einzelheiten der anderen
  App, auf die ein Leser dort keinen Zugriff hat).
- „Neu“ sind die letzten 7 Tage, einstellbar von 1 bis 60.
- Ist die andere App weg, zeigt die Seite den eigenen Teil und einen Hinweis, statt zu scheitern.
- Beide Apps zeigen höchstens 10 Zeilen je Spalte in ihrem Feed, die Seite 12 je Spalte.
- Der Feed ist ein eigener Weg zwischen den Apps und kein Umweg über Hermes oder die
  Webhooks; jede App hat ihre eigene Seite statt einer dritten, gemeinsamen App.
- Die Sätze eines Eintrags schreibt die App, aus der er kommt, in der Sprache der Seite.

## Für den Probebetrieb offen

- Die Antwort der anderen App wird ganz gelesen, bevor sie geprüft wird; eine Obergrenze für ihre
  Größe in Bytes gibt es nicht (nur für Einträge und Texte danach).
- Ob AudioARR auf YAMS die Version hat, die den Feed kennt (ältere antworten 404 und werden als
  „zu alt“ gemeldet).
- Wie lange der Feed von AudioARR bei einer großen Bibliothek braucht.
- Ob die Seitenleiste mit dem zusätzlichen Eintrag auf dem Handy noch gut zu schieben ist.
