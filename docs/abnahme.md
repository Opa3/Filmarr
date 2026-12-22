# Abnahme je Meilenstein

Checklisten für den Probebetrieb auf YAMS, bevor ein Meilenstein als erreicht
gilt (FP-24.4). Die Punkte prüfen das Ergebnis aus Sicht der Nutzung, nicht den Code: Was die
Tests abdecken, steht in [teststrategie.md](teststrategie.md), der durchgehende Test gegen die
Demo-Welt in `backend/tests/test_end_to_end.py`.

So geht es:

- Reihenfolge und Einrichtung: [probebetrieb.md](probebetrieb.md), dort auch die Punkte, die
  bisher nur gegen nachgebaute Dienste liefen.
- Je Punkt: erfüllt, nicht erfüllt (mit einem Satz, was zu sehen war) oder nicht geprüft.
- Was nicht erfüllt ist, wird ein Issue im Repo Filmarr mit dem Label des Unterprojekts
  (`FP-xx`).
- Das Ergebnis eines Durchgangs als Kommentar an Issue #104, mit Version von Filmarr und Datum.
  Keine Zugangsdaten, Tokens, Secrets oder internen Adressen in den Kommentar, keine
  Ausschnitte aus Compose-Dateien.

## M0 – Grundlagen

Ergebnis laut Plan: Ein leerer Container läuft, die Anmeldung über Keycloak geht, die CI ist
grün.

- [ ] Der Container startet mit dem Compose-Eintrag aus
      [betrieb.md](betrieb.md#compose-eintrag-für-yams), `docker ps` zeigt ihn nach einer halben
      Minute als `healthy`.
- [ ] Er läuft nicht als root: `docker top filmarr` zeigt beim Prozess die `PUID` von YAMS,
      und `${INSTALL_DIRECTORY}/config/filmarr` gehört `PUID:PGID`.
- [ ] Ohne Anmeldung zeigt Filmarr nur die Anmeldeseite; der Einrichtungscode steht im Log und
      legt genau einmal den lokalen Admin an.
- [ ] `https://requests.example.com` öffnet Filmarr mit gültigem Zertifikat; Einstellungen →
      Anmeldung zeigt als Redirect-URI eine Adresse mit `https://requests.example.com`.
- [ ] Ein Konto mit der Admin-Rolle aus Keycloak kommt über „Mit Keycloak anmelden“ herein, das
      Kontomenü zeigt den Namen aus Keycloak.
- [ ] Ein Konto ohne passende Zeile unter „Wer darf herein?“ landet auf „Kein Zugriff“.
- [ ] `/login?local` zeigt das Formular für den Notzugang, der lokale Admin kommt damit herein.
- [ ] Ein gespeichertes Secret (Keycloak) ist danach in der Oberfläche nicht mehr lesbar, und
      `docker logs filmarr` zeigt es nirgends.
- [ ] Systemseite: Die Version ist die des Releases, „Jetzt sichern“ legt eine Sicherung an,
      das Protokoll läuft mit.
- [ ] „Jetzt neu starten“ auf der Systemseite: Filmarr ist nach wenigen Sekunden wieder da, die
      Sitzung bleibt.
- [ ] Die CI auf `main` ist grün.
- [ ] Im Repo und in den Issues stehen keine Zugangsdaten.

## M1 – Verbindungen

Ergebnis laut Plan: Filmarr zeigt für jeden Dienst, ob er erreichbar ist, mit Version.

- [ ] Alle acht Dienste (Radarr, Sonarr, Seerr, Jellyfin, SABnzbd, qBittorrent, Prowlarr,
      Bazarr) stehen unter Einstellungen → Verbindungen als „Verbunden“, je mit der Version,
      die der Dienst selbst anzeigt.
- [ ] Die Übersicht zeigt oben dieselbe Zeile mit Name, Version und Stand je Dienst.
- [ ] Ein falscher API-Key (im Dialog, ohne zu speichern) ergibt bei „Verbindung testen“ einen
      verständlichen Satz, keinen Fehlercode.
- [ ] Ein gestoppter Dienst (etwa Bazarr kurz anhalten) steht nach höchstens zwei Minuten auf
      „Nicht erreichbar“, der Verlauf hat „Bazarr ist nicht erreichbar“; nach dem Start wieder
      „Verbunden“ und „wieder erreichbar“.
- [ ] Die Links auf den Karten öffnen den Dienst im Browser (Adresse für Links), Seerr unter
      `https://seerr.example.com`.
- [ ] „In Radarr eintragen“ und „In Sonarr eintragen“ legen dort je einen Webhook „Filmarr“ an
      (Settings → Connect); der Test des Dienstes beim Speichern geht durch.
- [ ] „In Seerr eintragen“ setzt Seerrs Webhook auf Filmarr; zeigte er vorher woandershin, hat
      Filmarr vorher gefragt.
- [ ] Nach einer Aktion in Radarr, Sonarr oder Seerr steht beim Webhook der Verbindung
      „Zuletzt empfangen“ mit der Zeit.
- [ ] Wahlweise: Das Webhook-Plugin in Jellyfin schickt beim Abspielen einen Webhook, die Karte
      von Jellyfin zeigt ihn.
- [ ] SABnzbd und qBittorrent mit leeren Kategorien: Downloads von AudioARR tauchen in Filmarr
      nicht auf.

## M2 – Überblick

Ergebnis laut Plan: Der Weg eines Titels von der Anfrage bis Jellyfin steht auf einer Seite.

- [ ] Nach dem ersten Abgleich zeigt Filme & Serien ungefähr so viele Filme wie Radarr und so
      viele Serien wie Sonarr. Die Übersicht meldet keinen Fehler im Abgleich.
- [ ] Drei bekannte Titel stichprobenartig (ein Film, eine laufende Serie, eine abgeschlossene
      Serie): Stand, Staffeln und Folgen in Jellyfin stimmen mit Sonarr und Jellyfin überein.
- [ ] Eine Serie, deren Folgen gerade importiert werden: Die Zahl der Folgen mit Datei steigt
      mit dem Import, nicht erst eine halbe Stunde später.
- [ ] Die Seite eines Titels zeigt die Spur mit Zeiten, die Downloads, die Anfragen aus Seerr
      und den Verlauf; die Links öffnen den Titel in Radarr/Sonarr, Seerr und Jellyfin.
- [ ] Anfragen zeigt die Anfragen aus Seerr mit Person und Stand; „Freigeben“ und „Ablehnen“
      wirken in Seerr, der Grund einer Ablehnung steht im Verlauf von Filmarr.
- [ ] Aktivität zeigt dieselben Downloads wie die Queue von Radarr und Sonarr, mit Client,
      Fortschritt und Restzeit; ein Staffelpaket steht einmal da.
- [ ] Ein Download, der hängt (etwa ein Import, der auf einen Menschen wartet), steht unter
      „Hängt“ mit den Worten von Radarr oder Sonarr.
- [ ] Die Seiten aktualisieren sich von selbst (Download-Fortschritt, neue Anfrage), auch über
      `https://requests.example.com` hinter dem Proxy, ohne neu zu laden.
- [ ] „Zuletzt angekommen“ auf der Übersicht zeigt jeden Titel einmal, auch nach einem
      Neustart von Filmarr.

## M3 – Hermes (erste nutzbare Version)

Ergebnis laut Plan: „Hol mir Film X“ im Chat legt die Anfrage in Seerr an und meldet, wenn der
Film in Jellyfin ist.

- [ ] Hermes kennt die Werkzeuge von Filmarr (`mcp_filmarr_…`) neben denen von AudioARR; nach
      einer Frage nach einem Film nimmt er Filmarr, nach einem Hörbuch AudioARR.
- [ ] „Hol mir Film X“: Hermes sucht, nennt Titel und Jahr und fragt nach, bevor er anfragt.
- [ ] Nach dem Ja steht die Anfrage in Seerr unter dem Konto von Hermes, sofort freigegeben,
      und in Filmarr unter Anfragen; Radarr sucht.
- [ ] Ist der Film in Jellyfin, schreibt Hermes von selbst in Matrix, dass er da ist, mit Link
      auf Jellyfin. Nur einmal.
- [ ] „Hol mir Staffel 1 von Serie Y“: Es wird nur Staffel 1 angefragt; die Meldung kommt, wenn
      Staffel 1 vollständig ist (davor wahlweise „Neu in Jellyfin: … Folgen“).
- [ ] „Wie weit ist X?“ beantwortet Hermes mit dem Stand aus Filmarr (lädt, Prozent, Restzeit
      oder hängt mit Grund).
- [ ] Ein Titel, der schon da oder schon angefragt ist, wird nicht doppelt angefragt; Hermes sagt
      das.
- [ ] Ein fehlgeschlagener Download eines Titels, dem Hermes folgt, kommt als Meldung in Matrix
      mit Grund und Link auf die Seite des Titels in Filmarr.
- [ ] Einen Dienst kurz anhalten: Hermes meldet „… ist nicht erreichbar“ und danach „wieder
      erreichbar“.
- [ ] „Rückmeldung testen“ unter Einstellungen → Hermes kommt im Chat an; ein falsches Secret
      in Hermes führt zu einem Fehler im Protokoll der Benachrichtigungen, nicht zu einer
      Nachricht.
- [ ] Benachrichtigungen: Jeder eingeschaltete Kanal bekommt „Verbindung testen“; ein echtes
      Ereignis (etwa eine neue Anfrage in Seerr) kommt über die Regeln an.
- [ ] Web-Push auf dem iPhone nach „Zum Home-Bildschirm“ (siehe
      [benachrichtigungen.md](benachrichtigungen.md)); ein Tippen öffnet die passende Seite.
- [ ] Ein Token, das unter Einstellungen → Hermes gelöscht wurde, sperrt Hermes aus; ein neues
      Token in `config.yaml` und `/reload-mcp` lässt ihn wieder herein.

## M4 – Eingriffe

Ergebnis laut Plan: Ein hängender Download oder Import lässt sich in Filmarr oder im Chat
lösen.

Die Punkte kommen mit den Arbeitspaketen FP-14.1 bis FP-14.8 (#75 bis #82). Schon jetzt fest:

- [ ] Hermes meldet, wenn für einen angefragten Titel nichts gefunden wird (`not_found`).
- [ ] Ein hängender Import wird eine Entscheidungskarte in Filmarr und eine Frage im Chat.
- [ ] Gelöscht wird nur nach Bestätigung.

## M5 – Rundherum

Ergebnis laut Plan: Filmarr ist im Alltag die eine Stelle für den ganzen Stack.

Die Punkte kommen mit den Arbeitspaketen (#74, #83 bis #89, #91 bis #94, #115 bis #118):
Untertitel, Kalender, Neu in Jellyfin und laufende Wiedergaben, Systemseite mit Speicherplatz,
Sicherung per Knopf, Statistik, Einführung, Wochenübersicht, Wiedergaben und „Nicht mehr
angeschaut“.

## M6 – Pflege & Optionales

Ergebnis laut Plan: nach Bedarf. Die Punkte kommen mit den Arbeitspaketen (#95 bis #101):
Aufräum-Vorschläge, Qualität, Personen und Rechte, Empfehlungen.
