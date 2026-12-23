# Oberfläche

Die Admin-Oberfläche von Filmarr: ein Rahmen mit Seitenleiste, die Anmeldeseite, die Übersicht,
die Einstellungen und die Systemseite. Aussehen „Graphit“ wie in AudioARR, Farben und Schriften
stehen in [architektur.md](architektur.md#oberfläche-frontend). Eine Request-App gibt es nicht,
Anfragen laufen über Seerr.

## Rahmen

- **Breit:** Seitenleiste mit den Seiten in Gruppen, oben im Inhalt das Feld „Suchen oder
  springen“ (Strg+K, auf dem Mac ⌘K), unten in der Seitenleiste das Kontomenü mit Sprache,
  Design, Farbthema und Abmelden.
- **Handy:** Kopfzeile mit Zeichen, Suche und Konto, darunter eine Leiste mit den Seiten, die
  sich waagrecht schieben lässt. Der Eintrag der offenen Seite steht immer im Bild.
- Das Springen-Feld findet Seiten und Reiter der Einstellungen über ihren Namen (keine
  Inhalte). Pfeiltasten wählen, Enter öffnet, Esc schließt. Die einzelnen Einstellungen findet das
  Suchfeld über den Reitern ([einstellungen.md](einstellungen.md#suche-in-den-einstellungen)).
- Sprache, Design und Farbthema gelten für den Browser (`localStorage`). Ohne Wahl folgt die
  Sprache dem Browser und das Design dem System; das Farbthema ist dann „Graphit“.

## Breite Bildschirme

Ab 2000 px Breite (Variante `uw` in `routes/layout.css`) nutzt die Oberfläche den Platz auf
Ultrawide-Monitoren. Darunter sieht alles aus wie bisher.

- Der Inhalt steht mittig und ist höchstens 2048 px breit, ab 2800 px Fensterbreite 2560 px
  (`--frame`, angewandt mit `uw:frame-x` auf `main` und die Kopfleiste).
- Die Zeilen von `RowList` stehen in mehreren Spalten (`uw-rows`). Die Karten der Einstellungen
  und der Systemseite fließen in Spalten (`uw-cards`).
- Seiten, die sich gestreckt schlecht lesen, bleiben schmal: `data-page="narrow"` (928 px) oder
  `data-page="detail"` (1280 px) auf einem direkten Kind von `main`.

## Farbthemen

Neben „System“, „Hell“ und „Dunkel“ gibt es das **Farbthema**: eine zweite, eigene Wahl. Jedes
Farbthema hat eine helle und eine dunkle Fassung, beides mischt sich frei („Rosé“ in Dunkel,
„Wald“ mit „System“ …). „Graphit“ ist der Auftritt, den Filmarr immer hatte, bleibt die Vorgabe
und ist das einzige Thema ohne Eintrag am Wurzelelement; alle anderen setzen
`data-palette="<id>"` dort. Es sind dieselben Themen wie in AudioARR.

| Kennung    | Name        | Vorbild                                                                                 | Hell: Grund / Akzent  | Dunkel: Grund / Akzent |
| ---------- | ----------- | --------------------------------------------------------------------------------------- | --------------------- | ---------------------- |
| `graphit`  | Graphit     | der Auftritt von Filmarr                                                                | `#f5f4ef` / `#18191a` | `#141516` / `#f1efe9`  |
| `espresso` | Espresso    | Flame, Thema „espresso“ (`#21211F`, `#D1B59A`) und die Kaffee-Palette von Coolors        | `#f6eee6` / `#7f5539` | `#21211f` / `#d1b59a`  |
| `hermes`   | Petrol      | Hermes-Dashboard, „Hermes Teal“ (`#041c1c`, Text `#ffe6cb`, Gold `#ffbd38`)             | `#f7f0e4` / `#0b6460` | `#041c1c` / `#ffbd38`  |
| `nous`     | Kobalt      | Hermes-Dashboard, „Nous Blue“ (hell `#E8F2FD` mit `#0053FD`, dunkel im Ton von GitHub)   | `#eaf3fd` / `#0053fd` | `#0d1117` / `#4a84fe`  |
| `midnight` | Midnight    | Hermes-Dashboard, „Midnight“ (`#08081c`, Text `#ddd6ff`, `#8b80e8`)                      | `#f4f1fc` / `#5b45d1` | `#08081c` / `#8b80e8`  |
| `ember`    | Ember       | Hermes-Dashboard, „Ember“ (`#160800`, Text `#ffd8b0`, `#d97316`)                         | `#fbf1e6` / `#af450a` | `#160800` / `#d97316`  |
| `rose`     | Rosé        | Hermes-Dashboard, „Rosé“ (`#1a0f15`, Text `#ffd4e1`, `#f9a8d4`)                         | `#fff4f7` / `#89023e` | `#1a0f15` / `#f9a8d4`  |
| `wald`     | Wald        | eigene Idee nach den Salbei-Paletten von Coolors (`#84a98c`, `#52796f`, `#354f52`)        | `#f2f5ee` / `#3f665c` | `#1d292c` / `#84a98c`  |

Die Dunkelwerte der Hermes-Themen sind die ihrer Dashboards, die hellen Fassungen sind abgeleitet
(gleiche Farbfamilie, helles Papier). Nicht übernommen sind „Mono“ (ist Graphit),
„Cyberpunk“ (Neongrün auf Schwarz, leuchtet und ist auf Dauer anstrengend) und „Slate“ (fast
dasselbe wie „Kobalt“ in Dunkel); „Hermes Teal (Large)“ ist nur eine größere Schrift. Die
Kennungen `hermes` und `nous` stammen von den früheren Namen und bleiben, damit eine
gespeicherte Wahl weiter gilt.

- **Gewählt** wird unter Einstellungen → Allgemein → Darstellung → „Farbthema“
  (`lib/components/PaletteChoice.svelte`, eine Liste mit kleiner Vorschau in Hell und Dunkel)
  und im Kontomenü (Vorschauen nebeneinander). Gemerkt wird es im Browser (`localStorage`,
  `filmarr.palette`), wie Sprache und Design (`lib/theme.svelte.ts`).
- **Vor dem ersten Bild** setzt das Skript in `app.html` das Farbthema und die Farbe der
  Browserleiste (`theme-color`); der Seite bleibt so jedes Aufblitzen in Graphit erspart. Die
  Tabelle dort (`grounds`) und `PALETTE_COLOURS` in `lib/palettes.ts` halten dieselben Gründe
  wie `layout.css`; `lib/palettes.spec.ts` prüft, dass alle drei übereinstimmen.
- **Flach**, wie der ganze Auftritt: nur einfarbige Flächen, kein Verlauf, kein Leuchten. Ein
  Test lässt jede Farbe ohne `#rrggbb` durchfallen.
- **Lesbar** ist keine Frage des Geschmacks, sondern ein Test (`lib/palettes.spec.ts`): Für jedes
  Thema, hell und dunkel, braucht Text auf allen vier Gründen (`surface`, `surface-raised`,
  `surface-sunken`, `surface-hover`) mindestens 7:1; leiser und blasser Text, Erfolg, Warnung,
  Info und Fehler mindestens 4,5:1; der Akzent mindestens 4,5:1 auf den Gründen und auf
  `accent-soft`, ebenso Schrift auf dem Akzent (`accent-fg`). Die zwei Diagrammfarben
  (`chart-1`, `chart-2`) gehören allen Themen und brauchen 3:1 auf Seite und Karte. Die Werte
  stammen aus den Vorbildern und wurden dort angepasst, wo sie diese Grenzen verfehlten; die
  vier Meldefarben leiten sich aus Graphits ab und bleiben als Farbfamilie erkennbar.
- **Ein neues Thema** braucht: die Kennung in `palettes` (`lib/palettes.ts`), die zwei Blöcke
  samt Medienabfrage in `layout.css` (hell, dunkel, `prefers-color-scheme: dark`),
  `PALETTE_COLOURS`, die Tabelle in `app.html`, Name und Satz in `common.de.ts` und
  `common.en.ts` (`palette.<id>.name`, `palette.<id>.text`). Die Tests melden, was fehlt oder
  zu blass ist.

## Eine Seite oder einen Reiter anlegen

Seiten der Seitenleiste und Reiter der Einstellungen melden sich selbst an
([Entscheidung 0004](adr/0004-module-melden-sich-selbst-an.md)). Niemand ändert dafür
`frontend/src/lib/admin/pages.ts`, das sammelt sie nur ein.

```ts
// frontend/src/lib/admin/pages/calendar.ts – ein Eintrag der Seitenleiste
import CalendarDays from '@lucide/svelte/icons/calendar-days';
import type { NavEntry } from '../pages.ts';

export default {
	route: '/calendar',
	label: 'nav.calendar',
	icon: CalendarDays,
	group: 'media',
	order: 30
} satisfies NavEntry;
```

```ts
// frontend/src/lib/admin/tabs/connections.ts – ein Reiter unter Einstellungen
import type { SettingsTab } from '../pages.ts';

export default {
	route: '/settings/connections',
	label: 'settings.tab.connections',
	order: 20
} satisfies SettingsTab;
```

Dazu die Seite selbst unter `frontend/src/routes/<route>/+page.svelte` und die Texte im
eigenen Bereich (`src/lib/i18n/messages/`). Dateien, die mit `_` beginnen, und Tests
(`*.spec.ts`) in diesen Ordnern sind keine Einträge. Ein Test prüft, dass jeder Eintrag einen
Text in beiden Sprachen hat.

Gruppen und Reihenfolge, damit sich parallele Threads nicht in die Quere kommen:

| Gruppe | Seiten (`order`) |
| --- | --- |
| `start` (ohne Überschrift) | Übersicht 10, Gesamtübersicht 20 (nur eingeschaltet) |
| `media` „Medien“ | Anfragen 10, Filme & Serien 20, Kalender 30, Untertitel 40, Wiedergaben 50, Vorschläge 60 (nur eingeschaltet, [ki.md](ki.md#vorschläge-aus-dem-verlauf-und-aus-eigenen-worten)) |
| `operation` „Betrieb“ | Eingriffe 5, Aktivität 10, Statistik 20, System 90 |
| `management` „Verwaltung“ | Einstellungen 90 |

Reiter der Einstellungen: Allgemein 10, Verbindungen 20, Anmeldung 30, Benachrichtigungen 40,
Eingriffe 45, Qualität 48, Hermes 50, KI 52 ([ki.md](ki.md)). Die Verbindungen zu den Diensten sind ein Reiter, keine eigene Seite.
Was davon schon da ist: Übersicht, Anfragen, Filme & Serien, Aktivität
([ueberblick.md](ueberblick.md)), Eingriffe ([eingriffe.md](eingriffe.md)), System,
Einstellungen mit Allgemein, Verbindungen, Anmeldung, Benachrichtigungen, Eingriffe und Hermes.

Eine Zahl neben dem Eintrag (was auf einen Menschen wartet) bringt der Eintrag selbst mit:
`badge` ist ein `NavBadge` mit `count`, einem Text für Bildschirmleser (`label`, mit
`{count}`) und `follow()`, das die Zahl aktuell hält. Das Layout ruft `follow()` auf, solange
jemand angemeldet ist; 0 oder `null` zeigt keine Zahl. Vorbild:
`frontend/src/lib/interventions/count.svelte.ts`.

Eine Seite, die erst in den Einstellungen eingeschaltet werden muss, bringt `shown` mit: eine
Funktion, die sagt, ob der Eintrag gerade in der Seitenleiste und im Springen-Feld steht. Sie
liest Zustand von Svelte (einen Schalter), also folgt die Seitenleiste ihr von selbst; die Seite
lässt sich über ihre Adresse trotzdem öffnen und sagt dann, dass sie aus ist. Vorbild:
`frontend/src/lib/admin/pages/dashboard.ts` ([gesamtuebersicht.md](gesamtuebersicht.md)).

Links auf einen Eintrag gehen über `resolve(anyRoute(entry.route))`. `resolve()` mit einer
Variablen vom Typ aller Routen lässt sich ab etwa 25 Routen nicht mehr übersetzen; `anyRoute`
aus `pages.ts` umgeht das. Ein Link mit festem Pfad bleibt `resolve('/system')`.

## Bausteine

| Baustein | Wofür |
| --- | --- |
| `PageHeader` | Titel einer Seite, setzt auch den Titel im Tab |
| `Card` | Abschnitt mit Überschrift, Text und Knöpfen rechts oben |
| `EmptyState` | Leerer Zustand mit Zeichen, Text und Aktion |
| `StatusBadge` | Etikett mit Punkt in den Farben aus `tone.ts` (`busy`, `ok`, `warn`, `danger`, `muted`) |
| `Segmented` | Umschalter mit zwei bis vier Werten |
| `MoreMenu` | Menü „Mehr“ für seltene Aktionen einer Zeile |
| `Poster` | Poster im Verhältnis 2:3 mit Platzhalter |
| `DataTable` | Tabelle, die am Handy in ihrem Rahmen scrollt statt die Seite zu verbreitern |
| `RowList` | Liste aus Zeilen, die am Handy umbrechen |
| `CopyField` | Wert zum Kopieren, etwa eine Adresse für Keycloak |
| `classes.ts` | Klassen für Knöpfe (`button.primary`, `button.secondary`, …) und Eingaben (`input`) |

Alle liegen in `frontend/src/lib/components/`. Löschen und andere Schritte, die sich nicht
zurücknehmen lassen, fragen mit einem zweiten Knopf an derselben Stelle nach, nicht mit einem
Dialog des Browsers.

## Einstellungen

Ein Abschnitt der Einstellungen wird in der Oberfläche als `SectionDef` beschrieben und mit
`SectionForm` gezeichnet (`frontend/src/lib/settings/`). Die Definition liegt beim Bereich, etwa
`src/lib/radarr/connection.ts`, nicht in einer gemeinsamen Liste.

```ts
export const general: SectionDef = {
	section: 'general',
	title: 'settings.general.title',
	description: 'settings.general.text',
	fields: [{ name: 'public_url', kind: 'url', label: 'settings.general.publicUrl' }]
};
```

- Feldarten: `text`, `url`, `select`, `number`, `toggle`, `secret`, `heading`. `when` zeigt ein
  Feld nur bei einem bestimmten Wert eines anderen.
- Gespeichert wird nur, was sich geändert hat. Ein Geheimnis kommt nie zurück in den Browser:
  Das Feld zeigt „hinterlegt“, leer bleibt der alte Wert, „Entfernen“ löscht ihn.
- Ohne `load` und `save` gehen die Werte an `/api/v1/settings/<section>`. Ein Abschnitt mit
  eigener API nennt `load`, `save` und `errorsOf` (so macht es Keycloak in
  `src/lib/auth/oidc.ts`).
- `test` bringt den Knopf „Verbindung testen“. Er schickt die Werte im Formular, gespeichert oder
  nicht, und zeigt das Ergebnis (`ServiceStatus` aus `src/lib/api/services.ts`: erreichbar,
  Name, Version, Meldung).
- Felder, die das Backend liefert und die Oberfläche noch nicht kennt, bekommen von selbst eine
  Eingabe unter „Weitere Einstellungen“. `ignore` nimmt Werte aus, die keine Einstellung sind.
- Fehler: Ob eine Adresse mit `http://` oder `https://` beginnt und ob eine Zahl gesetzt ist
  und in ihren Grenzen liegt, prüft der Browser vor dem Senden, den Rest das Backend (422 je
  Feld). Ein Fehler verschwindet, sobald sein Feld geändert wird.
- `initial` übergibt Werte, die die Seite schon geladen hat, `after` zeigt Eigenes unter den
  Feldern (Keycloak zeigt dort die Adressen zum Kopieren).

## Daten holen

- `apiRequest` aus `src/lib/api/client.ts` schickt Cookie und CSRF-Token mit und wirft bei
  einem Fehler `ApiError` (`status` ist `null`, wenn Filmarr nicht erreichbar war).
  `problemOf(error)` aus `problems.ts` liest daraus den Grund, den ein Mensch lesen kann, die
  Feldfehler einer Einstellung liefert `fieldErrors` aus `settings.ts`.
- Ein 401 heißt „abgemeldet“: Die Oberfläche lädt neu und landet auf der Anmeldeseite. Aufrufe,
  bei denen 401 „falsches Passwort“ bedeutet, schalten das ab.
- Jeder Bereich hat seine Aufrufe in einer eigenen Datei (`src/lib/api/<bereich>.ts`).

## Anmeldeseite

`/login` deckt alles ab: erster Start mit dem Code aus dem Log, lokale Anmeldung, Knopf für
Keycloak und, wenn so eingestellt, die direkte Weiterleitung dorthin (nicht bei `/login?local`).
Schickt Keycloak den Browser mit einem Fehler zurück (`?error=oidc_…`), steht der Grund über
dem Formular. `oidc_forbidden` (angemeldet, aber weder als Admin noch als Leser zugeordnet) zeigt die Seite
„Kein Zugriff“. Nach der Anmeldung geht es zur Seite, die vorher verlangt war (`?next=`, nur
Pfade innerhalb von Filmarr).

## Systemseite

Status mit Version, Datenbankstand, Laufzeit und Neustart, die wiederkehrenden Aufgaben (an,
aus, jetzt ausführen), die letzten Jobs (wiederholen, abbrechen, ältere laden), die
Sicherungen (anlegen, herunterladen, löschen) und das Protokoll ab einer Stufe, auf Wunsch
mitlaufend. Eingespielt wird eine Sicherung nur auf der Kommandozeile
([betrieb.md](betrieb.md#wiederherstellen)).

Der Name eines Jobs kommt aus dem Schlüssel `job.<art>` (etwa `job.system.backup`), ein
wiederkehrender zuerst aus `job.<name>`. Ein Bereich, der einen Job mitbringt, legt den
Schlüssel in seine eigene Textdatei. Das ist die eine Ausnahme von der Regel, dass Schlüssel
mit dem Bereich beginnen. Fehlt er, steht die Art da.

## Service Worker

`frontend/src/service-worker/index.ts` ist der Service Worker der Oberfläche; SvelteKit meldet
ihn selbst an. Heute zeigt er nur die Web-Push-Nachrichten (`push.ts`,
[benachrichtigungen.md](benachrichtigungen.md)) und speichert nichts zwischen. Ein weiterer
Teil kommt als eigenes Modul daneben und wird in `index.ts` eingehängt. Der Ordner hat eine
eigene `tsconfig.json` (Typen des Service Workers statt des Browsers); `pnpm check` prüft ihn
mit `tsc -p src/service-worker`, das Haupt-`tsconfig.json` nimmt ihn aus.

## Regeln

- Eine Seite ist am Handy (390 Pixel) nie breiter als der Bildschirm. Tabellen stehen in
  `DataTable`, Raster mit Text, der nicht umbrechen darf, bekommen
  `grid-cols-[minmax(0,1fr)]`, in Zeilen, die scrollen, kein `sr-only` (es verbreitert die
  Seite), sondern `aria-label`.
- Den Titel im Tab setzt nur `PageHeader` oder `providePageTitle(() => …)` aus
  `src/lib/title.svelte.ts`, nie ein eigenes `<svelte:head><title>`. Svelte setzt den Titel
  einer Elternseite nicht neu, wenn der einer Unterseite wegfällt.
- Keine Verläufe, kein Leuchten, keine Weichzeichner. Kontrollkästchen zeichnet `layout.css`.

## Von Claude gewählt

- Gruppen, Reihenfolge und die Namen der Seiten oben, die Übersicht als Platzhalter mit
  Verweis auf die Einstellungen, bis es Verbindungen gibt; danach zeigt sie den Stand der
  Dienste ([verbindungen.md](verbindungen.md#die-seite)).
- Sprache, Design und Farbthema je Browser statt am Konto: Es gibt nur Admins, meist eine Person.
- Neustart, Löschen einer Sicherung und Ersetzen des API-Keys fragen mit einem zweiten Knopf
  nach. Das Protokoll läuft alle 5 Sekunden mit und zeigt höchstens 500 Zeilen, die Jobs kommen
  zu je 50.
- Die Anmeldeseite schlägt nur beim ersten Start „admin“ als Benutzernamen vor.

## Für den Probebetrieb offen

- Anmeldung über den echten Keycloak, „Kein Zugriff“ mit einem Konto ohne Zuordnung.
- Neustart aus der Oberfläche im Container auf YAMS.
- Ein Blick am echten Handy, hell und dunkel.
