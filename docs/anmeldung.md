# Anmeldung

Filmarr ist ab dem ersten Start geschützt. Es gibt drei Wege hinein:

| Weg | Für wen | Wie |
| --- | --- | --- |
| Keycloak (OpenID Connect) | der normale Weg im Browser | Knopf „Mit Keycloak anmelden“ |
| Lokaler Admin-Zugang | Notzugang, falls Keycloak nicht erreichbar ist | Benutzername und Passwort |
| API-Key | Skripte und andere Dienste | Header `X-Api-Key` |

**Admins und Leser kommen hinein.** Alles unter `/api/` braucht eine Anmeldung als Admin, auch
`/api/docs`; Leser lesen nur die Teile, die ihre Seiten brauchen
([personen.md](personen.md#leser)). Der lokale Zugang und der API-Key sind immer Admin. Wer
über Keycloak kommt, ist nur dann Admin oder Leser, wenn eine Zuordnung es sagt
([unten](#wer-herein-darf)); alle anderen sehen „Kein Zugriff“. Offen bleiben nur `/healthz`, die Dateien der Oberfläche (sie enthalten keine Daten)
und die Routen, die die Anmeldeseite selbst braucht. `/mcp` für den Chat-Agenten liegt außerhalb
von `/api` und prüft sein eigenes Token ([hermes.md](hermes.md)).

Code: `backend/src/filmarr/core/auth/` (Logik, ohne FastAPI), `api/security.py` (Schutz aller
Routen), `api/v1/auth.py` (API), `integrations/identity/` (OpenID Connect).

## Erster Start

1. Den Einrichtungscode aus dem Log holen:
   `docker logs filmarr 2>&1 | grep "setup code"`
2. Filmarr im Browser öffnen. Die Anmeldeseite fragt nach dem Code, einem Benutzernamen und
   einem Passwort (mindestens 10 Zeichen).

Der Code wird bei jedem Start neu erzeugt, solange kein Admin-Zugang existiert. So kann niemand,
der Filmarr zufällig vor dir im Netz findet, den Zugang anlegen.

## Passwort vergessen

- **Mit Keycloak angemeldet:** Einstellungen → Anmeldung → neues Passwort setzen. Das bisherige
  Passwort wird dabei nicht verlangt.
- **Sonst:** `docker exec filmarr touch /config/reset-login` und den Container neu starten.
  Filmarr löscht dann das Admin-Passwort, meldet alle Sitzungen ab, löscht die Datei und
  schreibt einen neuen Einrichtungscode ins Log. API-Key und Keycloak-Einstellungen bleiben.

## Keycloak einrichten

In Keycloak (Realm deiner Wahl):

1. *Clients → Create client*: Typ „OpenID Connect“, Client ID zum Beispiel `filmarr`.
2. *Client authentication* einschalten (vertraulicher Client). Das Secret steht danach unter
   *Credentials*. Ein öffentlicher Client ohne Secret geht auch, PKCE wird immer verwendet.
3. *Authentication flow*: nur „Standard flow“.
4. *Valid redirect URIs*: die Redirect-URI, die Filmarr unter Einstellungen → Anmeldung anzeigt,
   zum Beispiel `https://filmarr.example.org/api/v1/auth/oidc/callback`.
5. Damit Filmarr Gruppen oder Rollen sieht, müssen sie im **ID-Token** stehen (*Client scopes →
   filmarr-dedicated → Add mapper → By configuration*, jeweils „Add to ID token“ an):
   - Gruppen: Mapper „Group Membership“, Token Claim Name `groups`.
   - Realm-Rollen als Gruppen: Mapper „User Realm
     Role“, Token Claim Name `groups`, „Multivalued“ an. Die Rollen erscheinen in Filmarr dann
     als Gruppen.
   - Rollen an ihrem üblichen Ort: bei den Mappern „realm roles“ und „client roles“ (Client
     scope `roles`) „Add to ID token“ einschalten. Filmarr liest `realm_access.roles` und die
     Rollen des eigenen Clients unter `resource_access.<client>.roles`.
6. Optional für „Beim Abmelden auch bei Keycloak abmelden“: *Valid post logout redirect URIs*
   mit der Anmeldeseite von Filmarr, zum Beispiel `https://filmarr.example.org/login`
   (Einstellungen → Anmeldung zeigt sie).

In Filmarr unter Einstellungen → Anmeldung:

- **Aussteller**: `https://<keycloak>/realms/<realm>`
- **Client-ID** und **Client-Secret** aus Keycloak
- Speichern, „Verbindung testen“ (prüft Aussteller, Metadaten und Signaturschlüssel), dann die
  Zuordnung eintragen, wer herein darf, „Anmeldung über Keycloak einschalten“ und noch einmal
  speichern.
- **Claim für den Benutzernamen**: Standard `preferred_username`. Fehlt er, nimmt Filmarr die
  E-Mail-Adresse und zuletzt die Keycloak-ID (`sub`).
- **Anmeldeseite direkt zu Keycloak weiterleiten** (`auto_redirect`): Die Anmeldeseite springt
  sofort zu Keycloak. `/login?local` zeigt trotzdem das Formular für den Notzugang.
- **Beim Abmelden auch bei Keycloak abmelden** (`logout_at_provider`, aus): „Abmelden“ führt
  danach über die Abmeldeseite von Keycloak zurück zur Anmeldeseite. Braucht Schritt 6 oben.
- Aus dem ID-Token merkt sich Filmarr außerdem `name` und `picture` (nur `https://`) für die
  Anzeige (Tabelle `users`).

Was Filmarr bei jeder Anmeldung prüft: Signatur des ID-Tokens gegen die Schlüssel des Realms
(nur asymmetrische Verfahren wie RS256, nie `none` oder das Client-Secret), Aussteller, Audience
und `azp`, Ablaufzeit (60 Sekunden Toleranz), Nonce, `state` aus einem Cookie, das 10 Minuten
gilt, und PKCE (S256).

„Abmelden“ in Filmarr beendet ohne „Beim Abmelden auch bei Keycloak abmelden“ nur die Sitzung
in Filmarr. Bei Keycloak bleibt man dann angemeldet, der nächste Klick auf „Mit Keycloak
anmelden“ geht also ohne Passwort durch.

## Wer herein darf

Die Zuordnung (Einstellungen → Anmeldung, „Wer darf herein?“, Einstellungsabschnitt `roles`)
ist eine Liste von Zeilen: Art (`group` für eine Gruppe, `role` für eine Rolle aus Keycloak),
Name, Rolle in Filmarr (`admin` oder `reader`, in der Oberfläche „Admin“ und „Leser“).

- Passt eine Admin-Zeile auf ein Konto, ist es Admin; passen nur Leser-Zeilen, ist es Leser.
  Die Reihenfolge der Zeilen spielt keine Rolle. Passt keine, kommt das Konto nicht
  herein: Es bekommt keine Sitzung, und die Anmeldeseite zeigt „Kein Zugriff“
  (`/login?error=oidc_forbidden`).
- **Ohne Zuordnung kommt über Keycloak niemand herein.** Das ist Absicht: Keycloak einschalten
  allein öffnet Filmarr für niemanden.
- Gruppen werden ohne führenden Schrägstrich verglichen (`/filmarr-admins` und
  `filmarr-admins` sind dasselbe), sonst genau so, wie Keycloak sie schreibt.
- Die Rolle wird bei **jeder Anfrage** neu ausgerechnet, aus den Gruppen und Rollen, die bei
  der Anmeldung im ID-Token standen. Wird eine Zeile entfernt oder Keycloak ausgeschaltet, enden
  die betroffenen Sitzungen mit der nächsten Anfrage. Wird jemand in Keycloak aus einer Gruppe
  genommen, wirkt das erst mit seiner nächsten Anmeldung, spätestens nach 7 Tagen;
  „Überall abmelden“ erzwingt sie sofort.
- Wer selbst über Keycloak angemeldet ist, kann sich nicht aussperren: Eine Änderung, nach der
  das eigene Konto kein Admin mehr wäre, lehnt Filmarr ab (409 `lockout`). Der lokale Zugang
  und der API-Key hängen nie an der Zuordnung.

Was ein Leser sieht und was nicht: [personen.md](personen.md#leser),
[Entscheidung 0006](adr/0006-leser-mit-liste-erlaubter-routen.md).

## Hinter einem Reverse-Proxy

Die Redirect-URI wird aus „Adresse von Filmarr“ gebildet (Einstellungen → Allgemein,
`general.public_url`). Ist sie leer, aus der Anfrage. Damit Filmarr hinter einem Proxy mit HTTPS
die richtige Adresse und die echte Adresse des Browsers sieht, die Umgebungsvariable
`FORWARDED_ALLOW_IPS` auf die Adresse des Proxys setzen (zum Beispiel `172.18.0.5`, Vorgabe
`127.0.0.1`). Ein ganzes Docker-Netz (`172.18.0.0/16`) geht auch, wenn der Proxy keine feste
Adresse hat; dann kann sich aber jeder Container darin als eine beliebige Adresse ausgeben. `*`
erlaubt das jedem, der Filmarr erreicht, und gehört nicht hinein: Filmarr warnt davor beim Start.
Mit der Variable wertet Filmarr `X-Forwarded-Proto` und `X-Forwarded-For` aus. Der Proxy muss
den `Host`-Header weitergeben (Traefik und Nginx Proxy Manager tun das).

Ohne diese Variable:

- zeigt die Seite eine Redirect-URI mit `http://`. Abhilfe: „Adresse von Filmarr“ eintragen.
- bekommen die Cookies kein `Secure`.
- zählt die Login-Begrenzung alle Fehlversuche unter der Adresse des Proxys.

## Sitzungen

- Cookie `filmarr_session`: verschlüsselt und signiert (Fernet), `HttpOnly`, `SameSite=Lax`,
  `Secure` bei HTTPS. Gilt 30 Tage ab der letzten Nutzung und wird einmal am Tag erneuert.
  Eine Anmeldung über Keycloak endet außerdem 7 Tage nach dem Anmelden, auch wenn Filmarr
  täglich genutzt wird: Gruppen und Rollen liest Filmarr nur dabei.
- Der Schlüssel dafür steht verschlüsselt im Einstellungsabschnitt `auth`. Ein neues Passwort
  oder „Überall abmelden“ erzeugt einen neuen Schlüssel. Alle anderen Sitzungen enden damit
  sofort, die eigene bekommt ein neues Cookie. Ein Neustart beendet keine Sitzung. Auch die
  Live-Aktualisierung einer offenen Seite endet mit der Sitzung.
- **Frisch angemeldet:** Was länger hält als eine Sitzung, braucht eine Anmeldung über Keycloak,
  die höchstens 10 Minuten her ist: ein neues lokales Passwort, ein neuer API-Key, ein neues
  Token für Hermes, die Einstellungen für Keycloak, die Zuordnungen und das Wiederherstellen
  einer Sicherung. Sonst antwortet Filmarr mit 403 `sign_in_again`, und die Oberfläche bietet
  „Neu anmelden“ an. Wem Keycloak den Zugang genommen hat, der kommt so mit einer alten Sitzung
  nicht dauerhaft hinein. Der lokale Admin ist davon nicht betroffen.
- **Jemandem den Admin-Zugang nehmen:** in Keycloak aus der Gruppe nehmen, dann in Filmarr
  „Überall abmelden“. Kannte die Person den API-Key, das Token für Hermes oder das lokale
  Passwort, diese ebenfalls erneuern: Sie gelten unabhängig von Keycloak weiter.
- **CSRF:** Ändernde Anfragen (POST, PUT, PATCH, DELETE) mit Sitzungs-Cookie brauchen den Header
  `X-CSRF-Token` mit dem Wert des lesbaren Cookies `filmarr_csrf`. Eine fremde Seite kann dieses
  Cookie nicht lesen. Anfragen mit `Sec-Fetch-Site: cross-site` werden immer abgelehnt.
- **Was der Browser darf** (`api/headers.py`): Skripte laufen nur von Filmarr selbst
  (`Content-Security-Policy`), fremde Seiten zeigen Filmarr nicht in einem Rahmen
  (`X-Frame-Options: DENY`), Dateitypen werden nicht geraten (`X-Content-Type-Options: nosniff`),
  andere Seiten erfahren keine Adressen (`Referrer-Policy: same-origin`), und Antworten der API
  bleiben in keinem Zwischenspeicher (`Cache-Control: no-store`).

## API-Key

- Einstellungen → Anmeldung → „API-Key erzeugen“ (`POST /api/v1/auth/api-key`). Der Key wird
  genau einmal angezeigt, Filmarr speichert nur seinen SHA-256-Hash. Ein neuer Key ersetzt den
  alten sofort.
- Verwendung: Header `X-Api-Key: <key>`. Als Query-Parameter wird er bewusst nicht angenommen,
  weil URLs in Logs landen. CSRF-Token sind mit API-Key nicht nötig.
- In `/api/docs` über „Authorize“ eintragen.
- Ein falscher Key wird abgelehnt (401), auch wenn der Browser zusätzlich ein gültiges
  Sitzungs-Cookie hat.
- Der Key ist für andere Programme gedacht und darf nicht alles, was ein angemeldeter Admin darf.
  Diese Wege antworten ihm mit 403, sie gehen nur mit einer Anmeldung:
  - die Anmelde-Einstellungen (Passwort, „Überall abmelden“, API-Key, Keycloak, Zuordnungen),
    weil sie entscheiden, wer Admin ist
  - [Sicherungen](betrieb.md#sicherungen) und Wiederherstellen, weil eine Sicherung alle
    Zugangsdaten enthält
  - eine neue Version installieren, die Einstellungen und das Token für Hermes
  - den Schalter für das [Teilen der Einstellungen](einstellungen-teilen.md) einschalten
- Verbindungen einrichten und ändern darf er. Eine Adresse auf einem anderen Server nimmt Filmarr
  aber nur zusammen mit dem Geheimnis an
  ([einstellungen.md](einstellungen.md#ein-geheimnis-bleibt-bei-seinem-server)).
- Im Verlauf heißt, was mit dem Key ausgelöst wurde, `user:api`.

## Schutz vor Raten

- Login, Einrichtung und Passwortänderung: höchstens 5 Fehlversuche je Adresse und 50 insgesamt
  in 15 Minuten. Danach antwortet Filmarr mit 429 und `Retry-After`, auch bei richtigem
  Passwort. Bei IPv6 zählt das ganze /64-Netz als eine Adresse. Das Heimnetz (private Adressen)
  hat eine eigene Gesamtgrenze, 200 Fehlversuche in 15 Minuten, damit niemand von außen den
  Notzugang dort sperren kann. Die Zählung liegt im Speicher, ein Neustart setzt sie zurück.
- Passwörter werden mit scrypt gehasht (N = 2¹⁵, r = 8, p = 1, etwa 32 MiB und 100 ms je
  Prüfung). Prüfungen laufen nacheinander, damit viele gleichzeitige Versuche weder den Speicher
  füllen noch die Zählung umgehen.
- Ein falscher Benutzername dauert so lange wie ein falsches Passwort.

## API

Alles unter `/api/v1/auth`. Die ersten sechs Zeilen gehen ohne Anmeldung, `GET /me` auch als
Leser, der Rest nur als Admin.

| Aufruf | Zweck |
| --- | --- |
| `GET /status` | Was die Anmeldeseite wissen muss: angemeldet, wer, Einrichtung nötig, Keycloak an |
| `POST /setup` | Erster Start: `setup_code`, `username`, `password`. 401 `invalid_setup_code`, 409 `setup_done`, 422 `invalid_username` oder `invalid_password` |
| `POST /login` | `username`, `password`. 401 `invalid_credentials`, 429 `throttled` mit `retry_after` |
| `POST /logout` | Beendet die Sitzung dieses Browsers. Nennt `provider_logout_url`, wenn auch bei Keycloak abgemeldet werden soll |
| `GET /oidc/login?next=/pfad` | Schickt den Browser zu Keycloak |
| `GET /oidc/callback` | Rückweg von Keycloak. Bei einem Fehler zurück zur Anmeldeseite mit `?error=oidc_<grund>`: `forbidden` (kein Zugriff), `denied` (abgebrochen), `state` (zu lange gewartet), `token` (ID-Token abgelehnt), `unavailable` (Keycloak nicht erreichbar), `disabled`, `provider` |
| `GET /me` | Name, Weg und Rolle der Anmeldung (auch mit API-Key, die folgenden nur mit Anmeldung) |
| `POST /password` | Neues Admin-Passwort (`current_password`, `new_password`), meldet alle anderen Sitzungen ab |
| `POST /sessions/revoke` | Überall abmelden, außer hier |
| `POST /api-key`, `DELETE /api-key` | API-Key erzeugen (201, einmalige Anzeige) oder löschen |
| `GET /settings` | Für die Einstellungsseite: Admin-Benutzername, API-Key hinterlegt, Keycloak-Einstellungen mit Redirect-URIs, Zuordnungen |
| `PATCH /oidc` | Keycloak-Einstellungen ändern. Nur gesendete Felder ändern sich, ein leeres `client_secret` löscht es |
| `POST /oidc/test` | Verbindung zu Keycloak prüfen, mit den gespeicherten Werten oder denen im Rumpf (auch ungespeicherte). Antwort `ok`, `message` |
| `PUT /roles` | Zuordnungen ersetzen: `{"mappings": [{"source": "group", "value": "filmarr-admins", "role": "admin"}]}`, `role` ist `admin` oder `reader`. 409 `lockout`, 422 bei leerem oder doppeltem Namen |

Fehler der Anmeldung haben die Form `{"detail": {"code": "...", "message": "..."}}`. Ändernde
Aufrufe können 403 `sign_in_again` antworten ([oben](#sitzungen)).

## Für Entwickler

- **Wer fragt:** `CurrentUserDep` aus `api/deps.py` liefert `Principal(name, method, role)`.
  `method` ist `local`, `oidc` oder `api_key`, bei API-Key-Zugriffen ist `name` immer `api`.
  Für den Verlauf: `actor=user.actor` (ergibt `user:<name>`).
- **Neue Router** sind ohne weiteres Zutun geschützt (`AuthMiddleware` in `api/security.py`):
  Alles unter `/api` ist nur für Admins, außer was `READER_ROUTES` für Leser öffnet
  ([personen.md](personen.md#für-andere-bereiche)).
- **Eine Route ohne Anmeldung** (ein Webhook, den ein Dienst aufruft) gibt es nur, wenn sie in
  `api/security.py` steht: ein fester Pfad in `PUBLIC_API_PATHS`, ein Pfad mit veränderlichem
  Teil als Präfix in `PUBLIC_API_PREFIXES` (zum Beispiel `"/api/hooks/"`). Derselbe Pfad gehört
  in die Liste `PUBLIC` in `backend/tests/test_api_protection.py`: Dieser Test geht alle Routen
  durch und schlägt fehl, wenn eine ohne Anmeldung antwortet, die dort nicht steht. Was unter
  einem offenen Pfad liegt, muss seinen Aufrufer selbst prüfen.
- **Ein Pfad außerhalb von `/api` mit eigenem Token** steht in `OWN_TOKEN_PATHS` in
  `api/security.py`, heute nur `/mcp`. Weder Sitzung noch API-Key gelten dort, und sein Token
  gilt nicht unter `/api`.
- **Nur mit Anmeldung:** Was der API-Key nicht öffnen darf, steht in `SIGN_IN_ONLY`
  (`api/security.py`). Eine neue Route, die Zugänge herausgibt oder ändert, gehört dazu. Hält ihre
  Wirkung länger als eine Sitzung, bekommt sie auch `dependencies=[FreshLogin]` (`api/deps.py`).
- **Tests:** Die Fixture `client` ist mit einem API-Key angemeldet, `signed_in` als Admin im
  Browser, `anonymous_client` ist ohne Anmeldung. Ein simuliertes Keycloak liegt in
  `backend/tests/auth/keycloak.py` (Beispiele in `backend/tests/auth/test_api_oidc.py`). Wer
  `CurrentUserDep` ohne Anmeldung testen will:
  `app.dependency_overrides[current_user] = lambda: Principal("test", AuthMethod.LOCAL, Role.ADMIN)`.
- **Aufbau:** OpenID Connect ist ein Adapter (`integrations/identity/oidc.py`, Schnittstelle
  `IdentityProvider` in `integrations/identity/base.py`). Gebaut wird er in `main.py`
  (`build_identity_provider`) bei jeder Anmeldung neu, damit geänderte Einstellungen sofort
  gelten. Tests ersetzen `AuthService.provider_factory`.

## Für den Probebetrieb offen

- Die Anmeldung gegen ein echtes Keycloak: Client anlegen, Redirect-URI, Test der
  Verbindung, Anmeldung mit einem Konto, das Admin sein soll, und mit einem, das es nicht sein
  soll („Kein Zugriff“).
- Welche Zuordnung passt. Legt ein Mapper die Realm-Rollen in den Claim `groups`, ist es eine
  Zeile der Art „Gruppe“ mit dem Namen der Rolle.
- Abmelden mit „Beim Abmelden auch bei Keycloak abmelden“ (braucht die Post-Logout-Adresse im
  Client).
- Cookies und Redirect-URI hinter dem Reverse-Proxy von YAMS (`FORWARDED_ALLOW_IPS`).
