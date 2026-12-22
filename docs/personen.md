# Personen

Jeder Dienst hat seine eigenen Konten: Seerr kennt „anna_s“, Jellyfin „Anna (iPad)“, Keycloak
„anna“. Eine **Person** in Filmarr fasst diese Konten zusammen, dazu den Namen, unter dem sie
dem Chat-Agenten schreibt. Danach zeigt Filmarr den Namen der Person statt der einzelnen Konten.

Seite: Einstellungen → Personen (`frontend/src/routes/settings/people/`,
`frontend/src/lib/people/`). Code: `backend/src/filmarr/core/people/`, API
`api/v1/people.py`, Tabellen `people` und `person_accounts` (Migration `0011`,
`db/models/people.py`).

## Konten einer Person

| Art | Woher | Schlüssel |
| --- | --- | --- |
| Seerr | live aus Seerr (bis zu 500 Personen) | die Nummer der Person in Seerr |
| Jellyfin | die Konten, die Filmarr für die Wiedergaben kennt (`media_accounts`, [wiedergaben.md](wiedergaben.md)) | die Kennung des Kontos (32 Hex-Zeichen) |
| Anmeldung | wer sich bei Filmarr angemeldet hat (`users`, [anmeldung.md](anmeldung.md)): der lokale Zugang und die Namen aus Keycloak | der Benutzername |
| Chat | von Hand eingetragen | wie Hermes die Person nennt, etwa die Matrix-Kennung `@anna:example.org`; klein geschrieben gespeichert |

- **Ein Konto gehört zu höchstens einer Person.** Wer es einer zweiten geben will, nimmt es
  der ersten vorher weg; sonst lehnt Filmarr ab (409 `account_taken`, mit dem Namen der
  Person).
- Eine Person darf von jeder Art mehrere Konten haben (etwa zwei Jellyfin-Konten).
- Gespeichert wird der Schlüssel und der Name, den das Konto beim Speichern hatte. Angezeigt
  wird der Name, den der Dienst jetzt nennt; listet der Dienst das Konto nicht mehr, steht
  „nicht mehr da“ daneben. Ist Seerr nicht verbunden oder antwortet nicht, gelten seine Konten
  nicht als verschwunden.
- Eine Person entfernen vergisst nur die Zuordnung. In Seerr, Jellyfin und Keycloak ändert
  sich nichts.

## Vorschläge

Filmarr schlägt vor, welche Konten zusammengehören (`core/people/suggest.py`):

1. **Seerr kennt das Jellyfin-Konto:** Seerr meldet seine Personen über Jellyfin an und
   speichert die Kennung des Jellyfin-Kontos.
2. **Gleiche E-Mail-Adresse** bei einer Person in Seerr und einer Anmeldung über Keycloak.
3. **Gleicher Name** bei einer Anmeldung und einem Jellyfin-Konto, das Jellyfin noch listet
   (Jellyfin mit Anmeldung über Keycloak, etwa per SSO-Plugin).

Konten, die über diese Hinweise oder über eine Person zusammenhängen, bilden eine Gruppe. Eine
Gruppe ohne Person mit mindestens zwei Konten wird ein Vorschlag für eine neue Person (Name aus
Seerr, sonst Jellyfin, sonst der Anmeldung). Hängt an einer Gruppe genau eine Person und dazu
Konten ohne Person, schlägt Filmarr vor, sie dieser Person zu geben. Berührt eine Gruppe zwei
Personen, schlägt Filmarr nichts vor. Namen im Chat rät Filmarr nie.

„Übernehmen“ legt die Person an oder gibt ihr die Konten, „Anpassen“ öffnet das Formular damit.
E-Mail-Adressen verlassen Filmarr dabei nicht: Die API nennt nur den Grund, nie die Adresse.

## Wo die Person erscheint

- **Anfragen** (Seite Anfragen, Titelseite): „angefragt von“ nennt die Person zum Seerr-Konto.
  Der Filter nach der Person (`GET /api/v1/requests?requested_by=<Name>`) findet die Anfragen
  aller ihrer Seerr-Konten; der Name aus Seerr findet sie weiterhin auch.
- **Wiedergaben** (Seite Wiedergaben, „Läuft gerade“, „Gesehen von“, „Nicht mehr
  angeschaut“): der Name der Person zum Jellyfin-Konto (`account_names` in
  `core/playback/queries.py`). Gefiltert wird weiter nach dem Konto.
- **Nicht** umgebaut: die Statistik zählt keine Personen, der Filter „angefragt von“ der
  Ansicht „Nicht mehr angeschaut“ und der Verlauf (`events`) behalten die Namen aus Seerr.
- **Hermes** (`list_requests`, `get_status`): `requested_by` nennt die Person.

## Hermes und mehrere Personen

Wer über Hermes etwas darf, steht an der Person, in „Über Hermes“:

| Wahl | Wert | Was die Person über Hermes darf |
| --- | --- | --- |
| Nichts | `none` | nichts; Hermes bekommt eine klare Absage. Standard für jede neue Person |
| Suchen und anfragen | `request` | suchen, anfragen unter dem eigenen Seerr-Konto mit dessen Rechten, nur die eigenen Anfragen sehen und abbrechen, Stand, Queue, Neues, Kommendes, Untertitel suchen. Keine Eingriffe, kein Löschen, keine Rückmeldungen |
| Alles, wie ein Admin | `admin` | alles, was Hermes kann; Anfragen sofort freigegeben. Eingriffe und Löschen nur mit ihren Schaltern |

Das gilt erst, wenn unter Einstellungen → Hermes **„Personen unterscheiden“** an ist. Aus (so
nach der Installation) zählt jede Nachricht als die des Betreibers, wie in 0.1.0, und die Wahl an
den Personen ändert nichts. Wie Hermes sagt, wer schreibt, und was er bekommt:
[hermes.md](hermes.md#mehrere-personen).

Damit Hermes eine Person erkennt, braucht sie ein Konto der Art **Chat** mit ihrem Namen im
Chat. Zum Anfragen braucht eine Person mit `request` außerdem ein Seerr-Konto. Ist „Personen
unterscheiden“ an und darf keine Person mit Namen im Chat alles, warnt die Seite: Dann lehnt
Hermes auch dich ab.

## Leser

Ein **Leser** schaut sich Filmarr an und ändert nichts, zum Beispiel jemand aus der Familie, der
sehen will, was gerade lädt. Leser gibt es nur über Keycloak: unter Einstellungen → Anmeldung,
„Wer darf herein?“, eine Zeile mit der Rolle „Leser“ für eine Gruppe oder Keycloak-Rolle
([anmeldung.md](anmeldung.md#wer-herein-darf)). Trifft ein Konto eine Admin- und eine
Leser-Zeile, ist es Admin.

| Sieht ein Leser | Sieht ein Leser nicht |
| --- | --- |
| Übersicht (ohne Zustand der Dienste und ohne „Läuft gerade“), Titel und Titelseite, Anfragen, Kalender, Aktivität, Eingriffe, Untertitel, Statistik | Wiedergaben (auch nicht „Wer hat es gesehen“ auf der Titelseite), Aufräumen, System, Einstellungen, Einrichtung, Verbindungen und ihre Zugangsdaten, Links in Radarr oder Sonarr |

- Alle Knöpfe, die etwas ändern, fehlen: Freigeben und Ablehnen, die Wege eines Eingriffs,
  „Jetzt prüfen“, „Abgleichen“, Löschen, Untertitel suchen und wählen. Der Rundgang fehlt
  auch, er zeigt Knöpfe und Einstellungen.
- Ruft ein Leser eine andere Seite über ihre Adresse auf, steht dort nur „Diese Seite ist nur
  für Admins“.
- Der Server prüft das unabhängig von der Oberfläche: Ein Leser bekommt nur Antworten auf die
  Leseaufrufe in `READER_ROUTES` (`api/security.py`), alles andere beantwortet er mit 403
  `admins only`. Einzige schreibende Ausnahme ist `POST /api/v1/account/seen` (welche
  Hinweise er schon gesehen hat).
- Im Kontomenü steht „Leser“ statt „Admin“.

## API

Alles unter `/api/v1/people`, nur für Admins.

| Aufruf | Zweck |
| --- | --- |
| `GET /people` | `people` (mit `hermes` und ihren Konten), `accounts` (alle bekannten Konten, mit `person_id`), `suggestions` (`person_id` oder `null`, `name`, `accounts`, `reasons`: `seerr_jellyfin`, `email`, `name`), `seerr` (`state`: `ok`, `no_connection`, `error`, mit `message`), `hermes_people` (ob „Personen unterscheiden“ an ist) |
| `POST /people` | neue Person: `name`, wahlweise `hermes` (`none`, `request`, `admin`; Standard `none`), `accounts` (`[{kind, key}]`). 201 mit der Person |
| `PATCH /people/{id}` | `name`, `hermes` und/oder `accounts` (ersetzt alle Konten); nur was mitkommt, ändert sich |
| `DELETE /people/{id}` | Person vergessen, 204 |

Fehler: 404 `not_found`, 409 `account_taken` (mit `kind`, `key`, `person`, `person_id`), 422
`invalid_account` (ein Schlüssel passt nicht zu seiner Art, etwa ein Jellyfin-Konto, das keine
32 Hex-Zeichen hat).

## Für andere Bereiche

- `core/people/names.py`: `people_names(session)` gibt die Namen der Personen nach Seerr-Nummer
  (`seerr`) und Jellyfin-Konto (`jellyfin`); `PeopleNames.requester(seerr_id, name)` nimmt die
  Person, sonst den Namen aus Seerr. `seerr_ids_of(session, name)` für einen Filter nach der
  Person.
- `core/people/accounts.py`: `normalize_key(kind, key)` schreibt einen Schlüssel so, wie er
  gespeichert wird.
- **Eine neue Seite für Leser:** im Eintrag der Seite (`frontend/src/lib/admin/pages/<seite>.ts`)
  `readers: true` setzen, die Leseaufrufe der Seite in `READER_ROUTES` in
  `backend/src/filmarr/api/security.py` eintragen (und in `READER` in
  `backend/tests/test_api_protection.py`, der Test vergleicht beide), und jeden Knopf, der
  etwas ändert, hinter `access.readOnly` (`frontend/src/lib/auth/access.svelte.ts`) verstecken.
  Ohne diese Schritte bleibt eine neue Seite und jede neue Route nur für Admins.
- `core/hermes/caller.py`: `current_caller()` sagt einem Werkzeug von Hermes, für wen es läuft
  (`Caller` mit `name`, `access`, `seerr_ids`, `admin`, `owns(...)`). Ohne „Personen
  unterscheiden“ ist das `OPERATOR` (der Betreiber, wie bisher). Ein neues Werkzeug, das Anfragen oder
  Daten einer Person zeigt, filtert danach; eines mit `ToolSpec.switch` ist von selbst nur für
  Admins.

## Von Claude gewählt

Diese Punkte standen nicht im Auftrag und sind änderbar:

- Personen sind ein **Reiter der Einstellungen** (order 35, nach Anmeldung), keine eigene Seite.
- Der dritte Hinweis (gleicher Name bei Anmeldung und Jellyfin) kam dazu, für Jellyfin mit
  Anmeldung über Keycloak.
- Mehrere Konten einer Art je Person sind erlaubt; Namen im Chat werden klein geschrieben
  gespeichert und verglichen.
- Seerrs Personen werden nicht in einer Tabelle gehalten, sondern bei jedem Aufruf der Seite
  gefragt; gespeichert wird nur, was zu einer Person gehört.
- Die API gibt keine E-Mail-Adressen heraus, auch nicht an Admins.
- „Über Hermes“ hat drei Stufen statt einer Liste von Erlaubten; neue Personen dürfen nichts.
  Eine Person mit `request` fragt mit ihren eigenen Rechten in Seerr an (wartet also, wenn Seerr
  sie nicht automatisch freigibt); nur Admins sind sofort freigegeben wie bisher Hermes.
- Leser sehen die Untertitel-Seite und die Eingriffe, beides nur lesend (dass sie keine
  Wiedergaben sehen, ist Absicht). Es gibt eine Rolle für alle Leser,
  keine Liste erlaubter Seiten je Person.
- Admin gewinnt über Leser, unabhängig von der Reihenfolge der Zeilen (vorher entschied die
  erste passende Zeile, solange es nur Admins gab).
- Leser sehen auf der Übersicht keine Zustände der Dienste (die kommen aus den Verbindungen)
  und auf der Titelseite keine Links in Radarr und Sonarr.

## Für den Probebetrieb offen

- Ob ein echtes Seerr die Jellyfin-Kennung seiner Personen führt (nur bei Personen, die sich über
  Jellyfin angemeldet haben oder aus Jellyfin übernommen wurden).
- Ob die E-Mail-Adressen in Seerr und Keycloak übereinstimmen.
- Ob Hermes mit „Personen unterscheiden“ in jedem Aufruf den Absender mitschickt
  ([hermes.md](hermes.md#für-den-probebetrieb-offen)).
- Anmeldung eines Lesers über Keycloak mit einer echten Gruppe.
- Lief nur gegen nachgebaute Dienste und die Demo-Welt.
