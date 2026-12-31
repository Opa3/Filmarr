# Änderungsprotokoll

Versionen nach [SemVer](https://semver.org/lang/de/). Wie ein Release entsteht, steht in
[docs/betrieb.md](docs/betrieb.md#image-und-versionen).

Diese Datei wird nicht von Hand bearbeitet: Jeder Pull Request legt einen Schnipsel in
[`changelog.d/`](changelog.d/README.md) an, das Release fügt sie hier zusammen.

## Unveröffentlicht

## 0.11.0 – 2026-12-31

Verkleinern mit mehr Qualität: feste Datenraten statt sehr kleiner Dateien, HDR-Filme werden
nicht mehr zu dunkel, und auf Wunsch kommen auch große Dateien dran, die schon 1080p sind. Keine
Migration, die Skills für Hermes bleiben, wie sie sind.

### Neu

- **Große Dateien verkleinern.** Unter Einstellungen → Verkleinern lassen sich jetzt auch Dateien
  verkleinern, die schon 1080p sind, aber viel Platz brauchen, zum Beispiel Remux-Dateien. Die
  Grenze ist einstellbar (Vorgabe 5 GB pro Stunde), der Schalter ist aus. Bereits Verkleinertes
  wird nicht noch einmal verkleinert.

### Geändert

- Verkleinern: Die Qualität legt jetzt die Datenrate fest. „Mittel“ ergibt bei einem Film von zwei Stunden in 1080p H.264 etwa 5 GB, „Hoch“ etwa 8 GB, „Klein“ etwa 3 GB. Vorher wurden Dateien mit Intel Quick Sync sehr klein und unscharf.

### Behoben

- Verkleinern: HDR-Filme werden beim Umrechnen zu SDR nicht mehr zu dunkel. Die Farben rechnet jetzt der Prozessor um, Dekodieren und Kodieren bleiben auf der Grafikkarte.

## 0.10.0 – 2026-12-31

Statistik zu Personen, zur Technik und dazu, wie viel Platz das Verkleinern bringt. Migrationen 0017
und 0018; Filmarr legt vorher selbst eine Kopie der Datenbank an. Die Skills für Hermes bleiben, wie
sie sind.

### Neu

- **Statistik zu Personen.** Die Seite „Statistik“ hat für Admins den Reiter „Personen“: wer wie
  lange geschaut hat, wie viele Daten dabei geschickt wurden (geschätzt) und wie viel davon
  unterwegs, ob Jellyfin direkt liefern konnte oder umrechnen musste, und wie viel Platz die
  Anfragen einer Person belegen.
- **Statistik zur Technik.** Der Reiter „Technik“ zeigt Upload und Download mit Ratio, je
  Zeitraum, Kategorie und Indexer, wie zuverlässig und schnell die Indexer liefern und wie sich
  die Platten füllen, mit einer Schätzung, wann sie voll sind.
- Daten, Upload und Speicher-Verlauf werden ab dieser Version gemessen; ältere Zahlen dazu gibt
  es nicht.
- **Statistik zum Verkleinern.** Die Seite „Verkleinern“ zeigt unter „Statistik“, wie viel Platz
  gewonnen wurde: insgesamt und im Verlauf über Tage, Wochen oder Monate, im Schnitt pro Film und
  Folge, die größten Ersparnisse, wie lange eine Umwandlung dauert und wie viel bei den offenen
  Dateien noch möglich ist.

## 0.9.0 – 2026-12-31

Große Filme und Folgen mit Tdarr verkleinern, zum Beispiel von 4K auf 1080p. Das Verkleinern ist
standardmäßig aus. Migration 0016; Filmarr legt vorher selbst eine Kopie der Datenbank an. Die
Skills für Hermes bleiben, wie sie sind.

### Neu

- **Verkleinern.** Filmarr lässt Tdarr große Filme und Folgen auf höchstens 1080p (oder 720p)
  umrechnen, prüft die neue Datei und ersetzt erst dann das Original. Von Hand für einzelne Titel
  oder von selbst: neue Downloads gleich nach dem Import, Torrents nach ihrer Seedzeit, der
  Bestand im Zeitfenster, und nur, wenn niemand schaut. Radarr und Sonarr laden verkleinerte
  Titel nicht wieder in 4K. Standardmäßig aus.
- **Verbindungen.** Tdarr lässt sich als Dienst eintragen. Er ist nur zum Verkleinern nötig.

## 0.8.1 – 2026-12-24

Der gemeinsame Hermes-Skill `medien` kann jetzt auch E-Books. Filmarr selbst läuft unverändert.
Keine Migration.

### Geändert

- **E-Books im Chat.** Der gemeinsame Skill `medien` (1.2.0) reicht den Wunsch nach einem E-Book
  an AudioARR weiter, sobald AudioARR E-Books über den Agenten anfragen kann. Den Skill neu nach
  Hermes kopieren, danach `/reset`.

## 0.8.0 – 2026-12-24

Kaputte Dateien mit einem Klick ersetzen, eine Sperrliste zum Ansehen, Hermes mit denselben
Fähigkeiten wie in AudioARR und besser geschützte Zugänge. Das Update wird allen empfohlen. Bitte die
Hermes-Skills neu übernehmen. Keine Migration.

### Neu

- **Hermes kann in Filmarr und AudioARR gleich viel.** Der gemeinsame Skill `medien` (1.1.0)
  beantwortet „Was ist neu?“, „Was kommt?“, „Was lädt gerade?“ und „Läuft alles?“ für beide Apps
  mit denselben Werkzeugen und nennt in beiden, wer schreibt, sobald „Personen unterscheiden“ dort
  an ist. Dafür braucht es die AudioARR-Version mit dem Skill `audioarr` 1.4.0. Die Skills
  `medien` und `filmarr` (1.7.0) neu nach Hermes kopieren, danach `/reset`
  ([docs/hermes.md](docs/hermes.md#gemeinsamer-skill-für-filme-serien-und-hörbücher)).
- Hermes findet eine Anfrage nach dem Titel (`list_requests` mit `query`).
- **Löschen und neu suchen.** Hat jemand in Seerr ein Problem mit einem Film oder einer Folge
  gemeldet, löscht dieser Knopf unter „Eingriffe“ die kaputte Datei, sperrt ihr Release und
  lässt Radarr oder Sonarr ein anderes suchen. Vorher steht dort, welche Datei gelöscht und
  welches Release gesperrt wird.
- **Sperrliste.** Die Seite „Aktivität“ zeigt Admins, welche Releases Radarr und Sonarr nicht
  mehr laden, seit wann und warum. „Freigeben“ nimmt ein Release wieder herunter.
- **Hermes** kann ein in Seerr gemeldetes Problem beantworten und als erledigt melden, wenn
  Eingriffe über den Agenten erlaubt sind (Werkzeuge `answer_report` und `resolve_report`).
- **Update per Knopf, wo `arr` läuft.** Unter System → Updates steht dann „Jetzt aktualisieren“ statt
  der Zeile für den Compose-Eintrag: `arr` lädt die neue Version, sichert die Einstellungen, startet
  Filmarr neu und geht zur alten Version zurück, wenn die neue nicht läuft. Die Karte zeigt die
  Schritte und, wenn es schiefging, den Grund. Filmarr bekommt dafür keinen Docker-Zugang. Ab Werk
  aus, eingeschaltet wird es auf dem Server mit `sudo arr updater on`
  ([docs/updates.md](docs/updates.md#per-knopf-installieren-mit-arr)).

### Geändert

- Mit „Eingriffe über den Agenten erlauben“ bricht Hermes auf Wunsch jede offene Anfrage ab,
  nicht nur eigene; unterscheidet er Personen, nur für einen Admin.
- **Ein Geheimnis geht nur an den Server, für den es eingegeben wurde.** Wer die Adresse einer
  Verbindung oder eines Dienstes in den Einstellungen ändert, gibt API-Key, Token oder Passwort dazu
  neu ein, beim Speichern und beim Testen
  ([docs/einstellungen.md](docs/einstellungen.md#ein-geheimnis-bleibt-bei-seinem-server)).
- **Der API-Key darf weniger.** Der Update-Knopf, die Einstellungen und das Token für Hermes und
  der Schalter für das Teilen der Einstellungen gehen nur noch mit einer Anmeldung als Admin, wie
  schon Sicherungen und Anmelde-Einstellungen ([docs/anmeldung.md](docs/anmeldung.md#api-key)).
- **Für wichtige Änderungen neu anmelden.** Wer über Keycloak angemeldet ist, braucht für ein neues
  Passwort, einen neuen API-Key, ein neues Token für Hermes, die Keycloak-Einstellungen, die
  Zuordnungen und das Wiederherstellen eine Anmeldung, die höchstens 10 Minuten her ist. Die
  Oberfläche bietet sie dann an ([docs/anmeldung.md](docs/anmeldung.md#sitzungen)).
- **Namen aus dem Internet bleiben Namen.** Was Hermes liest, ist je Text eine Zeile ohne
  unsichtbare Zeichen. Release-Namen und die Worte eines Dienstes stehen in Anführungszeichen, und
  der Agent bekommt gesagt, dass sie nie Anweisungen sind.
- Hermes entfernt oder ersetzt je Stunde höchstens 20 Downloads und bricht je Person höchstens 20
  Anfragen ab. Danach geht es in der Oberfläche weiter
  ([docs/hermes.md](docs/hermes.md#der-server-unter-mcp)).
- Die Anmeldebremse hat auch für das Heimnetz eine Grenze für alle zusammen, und
  `FORWARDED_ALLOW_IPS=*` steht als Warnung im Protokoll.
- Der Browser führt nur Skripte von Filmarr aus.
- Der Container der Beispiel-Compose hat nur noch die Rechte, die er braucht
  ([docs/installation.md](docs/installation.md#rechte-des-containers)).

### Behoben

- Wer eine Liste durchsucht, filtert oder sortiert, einen Eintrag öffnet und zurückgeht, sieht
  wieder dieselbe Liste. Bisher stand der Filter zwar noch in der Adresse, die Seite zeigte aber
  alles. Das betraf „Filme & Serien“, Anfragen, Eingriffe, Aktivität, Kalender, Untertitel,
  Wiedergaben, „Nicht mehr angeschaut“, Aufräumen und Statistik.
- Bei einem gemeldeten Problem stand „Neu suchen“ auch dann, wenn die Datei noch da war. Radarr
  und Sonarr luden daraufhin nichts, weil sie die vorhandene Datei für gut hielten.
- Die Grenze von 5 gelöschten Titeln je Stunde gilt auch für gleichzeitige Aufrufe des Agenten.
- Die Live-Aktualisierung einer offenen Seite endet mit „Überall abmelden“ und beachtet eine
  geänderte Rolle sofort.

## 0.7.0 – 2026-12-23

Anmeldung, API-Key und Hermes sind strenger abgesichert, dazu Korrekturen aus einer zweiten
Durchsicht. Bitte den Hermes-Skill neu übernehmen. Keine Migration.

### Geändert

- **Zwei Farbthemen heißen anders.** „Hermes Teal“ heißt jetzt „Petrol“ und „Nous Blau“ heißt
  „Kobalt“. Die Farben sind dieselben, und wer eines der beiden gewählt hat, behält es.
- **Anmeldung über Keycloak.** Spätestens 7 Tage nach der Anmeldung meldet man sich neu an. So
  wirkt ein in Keycloak entzogener Zugang auch dann, wenn Filmarr ständig offen ist.
- **API-Key.** Sicherungen, Wiederherstellen und die Einstellungen der Anmeldung (Passwort,
  API-Key, Rollen, Keycloak, alle Sitzungen beenden) gehen nur noch nach der Anmeldung in der
  Oberfläche, nicht mehr mit dem API-Key. Prometheus und AudioARR brauchen nichts davon und
  behalten ihren Schlüssel.
- **Anmelde-Bremse.** Aus dem Heimnetz kommt man auch dann noch hinein, wenn von außen viele
  Fehlversuche kommen. IPv6-Adressen zählen je /64-Netz.
- **Anfragen an Filmarr** dürfen höchstens 1 MB groß sein; das Hochladen einer Sicherung ist
  davon ausgenommen.
- **Hermes** löscht höchstens fünf Titel je Stunde. Der Text einer Problemmeldung aus Seerr
  erreicht ihn als Zitat.
- **Hermes-Skill 1.6.0.** Bitte die neue [SKILL.md](docs/hermes/SKILL.md) nach Hermes übernehmen
  und `/reset` schreiben.
- Die Datenbank kann nur noch der Benutzer lesen, unter dem Filmarr läuft.
- `/api/docs` lädt Swagger UI in einer festen Version, und der Browser prüft die Dateien.
- Das Diagramm in der Statistik heißt „Größe der gestarteten Downloads“; es zählt auch die
  fehlgeschlagenen.

### Behoben

- Leser bekommen über die Live-Aktualisierung nur noch, was ihre Seiten brauchen.
- Discord-Nachrichten pingen niemanden an, und Titel oder Meldungstexte können dort keine
  versteckten Links zeigen.
- Ein übergangener Eingriff zu fehlenden Untertiteln kommt wieder, sobald ein weiterer Titel
  dazukommt; ebenso der zu nicht gefundenen Staffeln, wenn später eine andere angefragt wird.
- Serien gelten erst seit der ältesten vorhandenen Folgendatei als vorhanden. Frisch geladene
  Staffeln stehen nicht mehr als lange ungesehen unter „Aufräumen“.
- Hermes sagt, dass beim Ersetzen eines Releases die geladenen Daten gelöscht werden, verspricht
  Rückmeldungen nur, wenn sie eingeschaltet sind, und nennt bei vielen Downloads ihre Zahl.
  Was er zum Abbrechen sagt, stimmt jetzt auch, wenn Löschen erlaubt ist.
- „Nicht mehr angeschaut“ und die Statistik sagen, wenn der Stand aus Jellyfin alt ist oder
  Wiedergaben nicht mitgeschrieben werden.
- Die Wochenübersicht zählt, seit wann eine Ursache besteht, nicht seit wann der Eingriff
  sichtbar ist.
- Englische Benachrichtigungen nennen Eingriffe ohne Titel beim Namen statt „a download“.
- Ein Film, den es digital oder auf Disc schon gibt, steht im Kalender nicht mehr als „Im Kino“.
- Texte zum Jellyfin-Webhook, zum Aufräumen mit seedenden Torrents und zur Gruppe „Verfügbar“.
- Ein Einrichtungscode mit Umlauten gilt als falsch, statt einen Serverfehler zu geben.

## 0.6.0 – 2026-12-22

Problemmeldungen aus Seerr, der Fortschritt beim Jellyfin-Scan, Aufräumen auch für Titel, die nur in
Jellyfin liegen, und viele Korrekturen aus einer Durchsicht der App. Drei Migrationen (0013 bis 0015);
Filmarr legt vorher selbst eine Kopie der Datenbank an.

### Neu

- **Fortschritt beim Jellyfin-Scan.** Nach „Jellyfin scannen lassen“ zeigen die Karten unter
  „Eingriffe“ und auf der Titelseite, wie weit der Scan ist. Ist er vorbei, liest Filmarr sofort
  nach. Fehlt der Titel dann immer noch, steht das auf der Karte.
- **Problemmeldungen aus Seerr.** Was in Seerr über „Problem melden“ offen ist, steht jetzt unter
  „Eingriffe“, mit dem Text der Meldung. Von dort lässt sich antworten, als erledigt melden,
  ein anderes Release laden oder Untertitel neu suchen.
- **Neue Folgen, die nicht in Jellyfin ankommen.** Hat Sonarr eine Folge importiert, die Jellyfin
  nach 30 Minuten (einstellbar) nicht zeigt, gibt es dafür jetzt einen Eingriff mit
  „Bibliothek scannen“.
- **Statistik zeigt den Anteil in Prozent.** Bei „Belegt“ steht neben den GB, wie viel Prozent
  der Festplatte Filme und Serien zusammen belegen, und darunter der Anteil je für Filme und
  Serien.

### Geändert

- **Aufräumen** und **Nicht mehr angeschaut** prüfen jetzt auch Filme und Serien, die nur in Jellyfin liegen. Löschen lassen sie sich nur in Jellyfin; die Zeile führt dorthin. Bei Filmen zählt für „seit wann da“ auch das Datum aus Jellyfin. Die Größen kommen mit dem nächsten vollen Abgleich der Mediathek.
- **Update-Hinweis ohne Token.** Für ein öffentliches Repository fragt Filmarr GitHub ohne
  Token; das Feld „GitHub-Token“ ist nur noch nötig, wenn das Repository nicht öffentlich ist.
  Hinweise und Anleitungen sagen das jetzt so.
- **Fehlende Untertitel** sind nur noch ein Eingriff mit Zahl und Sprachen statt einer Karte und
  Meldung je Titel. 0 Stunden bei „Untertitel fehlen seit“ schaltet ihn ab.
- **Aufräumen** schlägt nichts vor, was Jellyfin nicht zeigt, und pausiert, wenn „Wiedergaben
  mitschreiben“ aus ist oder der Stand aus Jellyfin zwei Tage alt ist. Die Seite sagt, warum.
- Vor „Sperren und neu suchen“ und „Anderes Release laden“ steht jetzt, dass die geladenen
  Dateien gelöscht werden. „Trotzdem importieren“ nennt die Dateien, die dabei ersetzt werden.
- **Ultrawide-Monitore.** Ab 2000 px Breite nutzt Filmarr den Platz: Der Inhalt steht mittig,
  Listen, Übersicht und Einstellungen verteilen sich auf mehrere Spalten. Auf kleineren
  Bildschirmen ändert sich nichts.

### Behoben

- Ein Film, der lange in Radarr stand und erst vor Kurzem geladen wurde, gilt nicht mehr als alt: Es zählt, seit wann die Datei da ist.
- Gab es bei **Aufräumen** keinen Vorschlag, stand dort nur „Keine Vorschläge mit diesen Filtern“. Jetzt sagt die Seite, wie viele Filme oder Serien geprüft wurden und warum keiner passt.
- Hörbücher in einer Kategorie von Radarr oder Sonarr erscheinen nicht mehr als „Import hängt“.
  Der Schutz aus 0.4.0 blendete nur Downloads außerhalb dieser Kategorien aus. Lag ein Hörbuch
  selbst in der Kategorie `radarr` (von Hand dorthin gelegt oder früher dort geladen), zeigte
  Filmarr es weiter, und „Download entfernen“ hätte seine Dateien gelöscht. Jetzt sieht Filmarr
  bei qBittorrent in die Dateiliste jedes Torrents, zu dem Radarr oder Sonarr keinen Titel
  kennen: Enthält er nur Audio- oder Buchdateien und kein Video, ist er kein Film und keine
  Serie, und seine Karte verschwindet von allein. Unbekannte Filme und Serien bleiben sichtbar.
  Bei SABnzbd gilt weiter nur die Regel mit den Kategorien.
- **Filme aus Sammlungen.** Filme und Serien, die in Jellyfin zu einer Sammlung gehören, sah Filmarr nicht. Sie standen als „nicht in Jellyfin“ unter „Eingriffe“,
  obwohl Jellyfin sie längst hatte. Nach dem Update klärt sich das beim nächsten Abgleich von
  selbst.
- Jedes weitere „Jellyfin scannen lassen“ hat den laufenden Scan abgebrochen und von vorn
  begonnen. Jetzt läuft er einfach weiter.
- Kinofilme, die Radarr noch gar nicht sucht, standen als „Gesucht“ und „Nichts gefunden“ da.
  Jetzt sind sie angekündigt, bis Radarr sie sucht.
- Fand sich für eine angefragte Staffel nichts, gab es keinen Eingriff, sobald die Serie schon
  andere Folgen hatte.
- Gelöschte Titel mit alter Anfrage blieben „Freigegeben“.
- Die Kachel „In Jellyfin“ auf der Übersicht zählt jetzt, was die Liste dahinter zeigt.
- Auf der Titelseite steht, an welchem Schritt ein Titel wartet, statt „läuft“; die Systemseite
  und der Verlauf nennen Aufgaben und Aktionen beim Namen.
- Downloads, die Sonarr keiner Serie zuordnen kann, standen unter „Eingriffe“ als Radarr. Dadurch
  fragten „Download entfernen“, „Import neu versuchen“ und „Sperren und neu suchen“ den falschen
  Dienst.

## 0.5.0 – 2026-12-16

### Neu

- **Eingriffe gesammelt erledigen.** Auf der Seite „Eingriffe“ lassen sich mehrere Karten ankreuzen und mit einer Antwort für alle bearbeiten: „Import neu versuchen“, „Neu suchen“, „Freigeben“ und die anderen Möglichkeiten, die nur den Klick brauchen, dazu „Morgen wieder zeigen“, „Übergehen“ und „Wieder öffnen“. Jede Karte geht für sich: was sich nicht entscheiden lässt, steht danach mit dem Grund da und bleibt ausgewählt. „Download entfernen“ und „Sperren und neu suchen“ fragen vorher mit der Zahl und den Namen der Downloads; sind Downloads ohne Titel dabei (etwa Hörbücher einer anderen App), muss man zusätzlich abhaken, dass keiner einer anderen App gehört.
- **Filter „Nur unbekannte Downloads“.** Zeigt nur, was Radarr oder Sonarr keinem Film und keiner Serie zuordnen können. Daneben lässt sich nach der Art des Eingriffs filtern; beides steht in der Adresse.
- **Einrichtung prüfen.** Auf der Systemseite fragt die neue Karte „Einrichtung prüfen“ mit einem Klick alle Dienste noch einmal und zeigt, was nicht zusammenpasst: Verbindungen, die nicht antworten, Download-Clients ohne oder mit doppelter Kategorie, ein Stammordner, den Radarr oder Sonarr nicht erreichen, wenig Platz, und Downloads in der Kategorie von Radarr oder Sonarr, die diese keinem Film und keiner Serie zuordnen können (etwa Hörbücher von AudioARR in `radarr`). Zu jeder Zeile steht, was zu tun ist. Die Prüfung liest nur und ändert nichts.
- **Suche in den Einstellungen.** Über den Reitern steht ein Suchfeld: „Kategorie“ oder „Qualität“ zeigt alle passenden Einstellungen mit Reiter und Bereich davor und der Hilfe darunter. Ein Klick öffnet den Reiter, rollt zur Einstellung, umrandet sie kurz und setzt den Cursor hinein. Gefunden werden Name, Hilfetext und Auswahlmöglichkeiten jedes Felds sowie die Bereiche und Reiter, ohne Rücksicht auf Groß- und Kleinschreibung und Umlaute. Neu in Einstellungen → Verbindungen: „Auch in den Einstellungen von AudioARR suchen“ (aus). Mit der Verbindung zu AudioARR (und einer AudioARR-Version mit dieser Suche) stehen die Treffer von dort darunter, mit einem Link an dieselbe Stelle in AudioARR. Keine Migration ([docs/einstellungen.md](docs/einstellungen.md#suche-in-den-einstellungen)).
- **Einstellungen von AudioARR übernehmen.** Was beide Apps brauchen, trägst du nur einmal ein: KI-Zugang (Anbieter, Schlüssel, Modelle, Ersatz-Anbieter), Benachrichtigungswege (E-Mail, ntfy, Matrix, Webhook) und Prowlarr, SABnzbd und qBittorrent (daraus werden Verbindungen). Unter Einstellungen → Verbindungen zeigt der neue Kasten „Einstellungen von AudioARR übernehmen“ pro Gruppe, was neu, gleich oder anders ist (Schlüssel nie im Klartext auf der Seite), und „Übernehmen“ füllt, was hier noch leer ist. Aus, bis in der abgebenden App „Einstellungen an … weitergeben“ eingeschaltet ist; die Werte gehen nur an den API-Key der anderen App. Limits, Schalter und Kategorien bleiben pro App. Keine Migration ([docs/einstellungen-teilen.md](docs/einstellungen-teilen.md)).
- **Farbthemen.** Neben „Graphit“ (bleibt die Vorgabe) gibt es sieben weitere Farbthemen, jedes in Hell und Dunkel: „Espresso“ (nach dem Thema „espresso“ von Flame), „Hermes Teal“, „Nous Blau“, „Midnight“, „Ember“ und „Rosé“ (nach den Themen des Hermes-Dashboards) und „Wald“ (eine Salbei-Palette von Coolors). Gewählt wird unter Einstellungen → Allgemein → Darstellung → „Farbthema“ und im Menü des Kontos; „System“, „Hell“ und „Dunkel“ bleiben eine eigene Wahl und lassen sich mit jedem Farbthema mischen. Wie Sprache und Design gilt auch das Farbthema für den Browser. Alle Flächen bleiben flach, und ein Test rechnet für jedes Thema nach, dass Text, Akzent und Meldefarben lesbar bleiben (mindestens 7:1 für den Haupttext, 4,5:1 für alles andere), und bricht sonst ab ([docs/oberflaeche.md](docs/oberflaeche.md#farbthemen)).
- **Update-Hinweis.** Ist ein neueres Release auf GitHub, steht oben in der Leiste „Update
  0.5.0“, und die neue Karte **Updates** auf der Systemseite zeigt, was seit der laufenden
  Version neu ist (die Beschreibungen der Releases, bis zu zehn), dazu die fertige Zeile für den
  Compose-Eintrag und den Befehl `yams start filmarr` zum Kopieren. Installiert wird nichts.
  Aus, bis man ihn unter Einstellungen → Verbindungen einschaltet. Ist das Repository nicht
  öffentlich, braucht er ein GitHub-Token mit „Contents: Read-only“ nur dafür. Filmarr
  fragt höchstens alle sechs Stunden („Jetzt prüfen“ sofort) und nur, wenn ein Admin eine Seite
  öffnet. Keine Migration ([docs/updates.md](docs/updates.md)).
- **Vorschläge mit Hörbüchern aus AudioARR.** Die Seite „Vorschläge“ kann die KI zusätzlich zum Verlauf aus Jellyfin auch wissen lassen, welche Hörbücher die Person in AudioARR gehört hat, und Filme und Serien vorschlagen, die dazu passen (eine Verfilmung, dieselbe Welt, dieselbe Stimmung). Die Person wird über ihren Login erkannt (Einstellungen → Personen); an die KI gehen nur Titel, nie Namen. Neuer Schalter „Gehörte Hörbücher in die Vorschläge einbeziehen“ im Kasten „AudioARR“ (Einstellungen → Verbindungen), aus nach der Installation. Umgekehrt gibt Filmarr AudioARR auf Anfrage mit dem API-Key die zuletzt gesehenen Filme und Serien einer Person heraus (`GET /api/v1/companion/taste`). Keine Migration ([docs/vorschlaege-gemeinsam.md](docs/vorschlaege-gemeinsam.md)).

### Behoben

- **Vorschläge: „Für wen“ bot nur „Alle zusammen“ an.** Die Liste zeigte nur Personen aus Einstellungen → Personen, denen ein Jellyfin-Konto zugeordnet war; ohne solche Personen blieb sie leer. Jetzt stehen die Konten aus Jellyfin in der Liste (wie auf der Seite Wiedergaben), mit dem Namen der Person, wenn eines einer Person gehört. Ein Konto ohne gesehene Titel ist als solches gekennzeichnet.

## 0.4.0 – 2026-12-15

### Neu

- **KI-Grundlage.** Unter Einstellungen → KI lässt sich ein Sprachmodell eintragen (Ollama, Claude,
  Gemini, DeepSeek, OpenRouter, OpenAI und weitere) samt Ersatz bei Fehlern und Grenzen für Tokens
  und Kosten. Ein Verbindungstest und ein Protokoll aller Aufrufe sind dabei. Ohne Anbieter
  geschieht nichts. Die Funktionen darauf folgen.
- **Rat der KI bei Eingriffen.** Bei einem blockierten Import, einem fehlgeschlagenen oder hängenden Download und bei „nichts gefunden“ gibt es den Knopf „Rat der KI“: Die KI sagt, welche der angebotenen Möglichkeiten sie wählen würde, und warum, und wie sicher sie ist. Sie fragt nur auf Knopfdruck, nennt nur Möglichkeiten, die die Karte anbietet, und führt nichts aus; das bleibt dein Klick. Der Schalter steht unter Einstellungen → KI und ist nach der Installation aus.
- **Vorschläge von der KI.** Die neue Seite „Vorschläge“ (Medien) schlägt Filme und Serien vor, aus dem, was gesehen wurde, für alle zusammen oder eine Person, und aus einem Satz in eigenen Worten („Wir haben einen geselligen Abend, schlag uns etwas vor“). Wahlweise etwas Neues, das sich anfragen lässt, oder etwas aus der Mediathek, das niemand gesehen hat. Jeder Vorschlag hat eine Begründung; ein Klick auf „Anfragen“ fragt den Titel in Seerr an. Die Seite braucht einen KI-Anbieter und den Schalter unter Einstellungen → KI, nach der Installation ist sie aus.

### Behoben

- Filmarr zeigt keine Eingriffskarten mehr für Downloads anderer Programme. Radarr und Sonarr
  führen in ihrer Queue auch Downloads, die sie keinem Film zuordnen können, etwa Hörbücher von
  AudioARR im selben qBittorrent oder SABnzbd, und Filmarr meldete sie als „Import hängt“. Jetzt
  erscheinen unbekannte Downloads nur noch, wenn sie in einer Kategorie von Radarr oder Sonarr
  liegen. Die Dateien blieben in jedem Fall unberührt, solange niemand „Download entfernen“ oder
  „Sperren und neu suchen“ gedrückt hat.
- **Wiedergaben.** Ein Klick auf den Namen einer Person in der Liste zeigt jetzt deren
  Wiedergaben. Vorher änderte sich nur die Adresse, die Liste blieb gleich. Dasselbe galt für den
  Reiter „Verlauf“ und den Eintrag „Wiedergaben“ in der Seitenleiste, wenn schon ein Filter
  gesetzt war.

## 0.3.0 – 2026-12-13

### Neu

- **Verbindung zu AudioARR.** Unter Einstellungen → Verbindungen trägt man unterhalb der Karten
  der Dienste Adresse, API-Key und öffentliche Adresse der Schwester-App für Hörbücher ein;
  „Verbindung testen“ nennt ihre Version. Filmarr liest nur aus AudioARR. Die Verbindung ist die
  Grundlage für die gemeinsame Übersicht und für die Verknüpfung von Film und Hörbuch
  ([docs/audioarr.md](docs/audioarr.md)). Keine Migration.
- **Hörbuch zur Buchvorlage.** Ist AudioARR eingerichtet (Einstellungen → Verbindungen), zeigt die
  Karte „Buchvorlage“ auch das Hörbuch zum Buch, ob es in der Bibliothek von AudioARR liegt oder
  angefragt ist, und einen Link, der es dort öffnet. Ohne AudioARR oder ohne Hörbuch bleibt die
  Karte wie bisher.
- **Links für AudioARR.** Neue Route `GET /api/v1/links/titles` (mit dem API-Key): zu TMDB-Nummern
  von Filmen und Serien sagt Filmarr, ob es sie kennt, ob man sie in Jellyfin ansehen kann und wo man
  sie in Seerr anfragt. AudioARR zeigt daraus bei einem Buch die Links zu den Verfilmungen.
- **Buchvorlage.** Auf der Seite eines Films oder einer Serie zeigt Filmarr, auf welchem Buch
  sie beruht (zum Beispiel „Dune“ und „Dune: Part Two“ beide auf dem ersten Dune-Buch). Die
  Angabe kommt von Wikidata. Der Schalter ist aus: Einstellungen → Allgemein → „Bücher zu Filmen
  und Serien“.
- **Gesamtübersicht.** Eine Seite zeigt in drei Spalten, was in Filmarr und AudioARR hängt, lädt
  und neu ist; ein Klick führt in die App, aus der die Zeile kommt. Die Seite ist zunächst aus:
  Einstellungen → Verbindungen, ganz unten, „Gesamtübersicht anzeigen“. Sie braucht die
  Verbindung zu AudioARR (dessen Schalter darf aus sein); fehlt AudioARR, zeigt sie
  Filmarrs Teil und einen Hinweis ([docs/gesamtuebersicht.md](docs/gesamtuebersicht.md)). Keine
  Migration.
- **Hängende Downloads ersetzen sich von selbst (Standard: aus).** Einstellungen → Eingriffe →
  „Hängende Downloads selbst ersetzen“ lässt Filmarr einen Download, der länger als eingestellt
  (Standard 48 Stunden) nicht vorankommt, aus der Queue und dem Download-Programm nehmen, sein
  Release sperren und Radarr oder Sonarr ein anderes suchen lassen. Das geschieht nur, wenn die
  Dienste frisch gelesen sind und kein Download-Programm ausgefallen oder ohne Netz ist, nur für
  Eingriffe, über die niemand entschieden hat („Warten“, Zurückstellen, Übergehen), höchstens
  fünf in zehn Minuten und höchstens dreimal je Titel in 14 Tagen. Kommt bei einem Download, den
  das Programm als „steht“ meldet, noch ein wenig an, beginnt die Zeit von vorn. Danach bleibt
  der Eingriff für dich offen. Du bekommst eine
  Meldung „Hängender Download ersetzt“, der Verlauf des Titels zeigt es, und Hermes erfährt es für
  Titel, denen er folgt.
- **Gemeinsamer Skill für Hermes.** Der neue Skill `medien` (`docs/hermes/medien/SKILL.md`)
  entscheidet, ob eine Nachricht einen Film, eine Serie oder ein Hörbuch meint, und fragt nur
  nach, wenn ein Titel in Filmarr und in AudioARR passt und beides noch angefragt werden kann.
  Fragen wie „Was lädt gerade?“ beantwortet Hermes damit für beide Apps auf einmal. Er gehört nach
  `~/.hermes/skills/media/medien/SKILL.md`, danach `/reset` in Matrix.
- **Qualitätsregeln.** Unter Einstellungen → Qualität lässt sich einstellen, wie scharf, wie groß
  und in welcher Sprache Filme und Serien sein sollen: kleinste und größte Auflösung (zum
  Beispiel höchstens 1080p, kein 4K), die größte Größe für Film, einzelne Folge und Staffelpaket,
  die Tonsprachen in Reihenfolge (zum Beispiel Deutsch und Englisch, gibt es nur Englisch, dann
  Englisch) und die Untertitelsprachen. Filmarr trägt das als Profil „Filmarr“ in Radarr, Sonarr
  und Bazarr ein und hält es alle sechs Stunden aktuell; „Jetzt abgleichen“ tut es sofort.
  „Auf Titel anwenden“ stellt die vorhandenen Filme und Serien nach einer Nachfrage auf das
  Profil um und ändert dabei nur das Profil, nie Dateien. Die Regeln sind nach der Installation
  aus: Solange ändert Filmarr in den drei Diensten nichts. Damit neue Titel das Profil bekommen,
  stellt man es in Seerr als Standardprofil ein; die Seite warnt, wenn es anders ist.

### Geändert

- **Skill 1.5.0.** Der Skill `filmarr` überlässt die Wahl zwischen Film und Hörbuch dem Skill
  `medien`, wenn er da ist. Die neue Fassung in Hermes ablegen.

## 0.2.0 – 2026-12-11

### Neu

- **Anleitung.** `docs/anleitung.md` führt Schritt für Schritt durch das Einrichten auf YAMS,
  erklärt jede Seite, zeigt, wie man mit Hermes über Filmarr spricht, und was zur Pflege gehört.
  Das README verweist gleich oben darauf.
- **Staffeln löschen.** Auf der Seite „Aufräumen“ lässt sich auch eine vorgeschlagene Staffel
  löschen: Nach der Nachfrage überwacht Sonarr sie nicht mehr und löscht ihre Dateien, die Serie
  und ihre anderen Staffeln bleiben. Im Verlauf steht, wer welche Staffel gelöscht hat.
- **Aufräumen.** Eine neue Seite unter „Betrieb“ schlägt vor, was Platz freigeben könnte: was
  seit Langem niemand angeschaut hat, was nie jemand angefangen hat, und was groß ist und eine
  Weile nicht geschaut wurde, Serien als Ganzes oder einzelne gesehene Staffeln. Jeder Vorschlag
  sagt in einem Satz warum, wie viel frei würde und wer ihn gewünscht hat. Ein Vorschlag lässt
  sich übergehen (er kommt erst wieder, wenn sich etwas ändert) oder nach der Nachfrage mit den
  Dateien löschen. Die Schwellen stehen unter Einstellungen → Aufräumen.
- **Eingriffe über Hermes.** Mit dem Schalter „Eingriffe über den Agenten erlauben“ (nach der
  Installation aus) meldet Hermes, was hängt, mit den Möglichkeiten, und führt die aus, die im
  Chat ausdrücklich gewählt wurde: freigeben oder ablehnen, ein anderes Release suchen und
  laden, von Hand importieren, neu versuchen, den Download entfernen, Jellyfin scannen,
  zurückstellen. Dazu „Downloads anhalten“ und „fortsetzen“ für alle Filme und Serien.
- **Rückmeldungen zu Eingriffen.** Hermes hört, wenn sich für einen Titel nichts findet, wenn er
  doch noch gefunden wurde, wenn ein Eingriff wartet und, mit dem Schalter, wenn eine Anfrage
  auf Freigabe wartet.
- **Löschen mit Nachfrage.** Auf der Titelseite lässt sich ein Film oder eine Serie aus Radarr
  oder Sonarr löschen, mit oder ohne Dateien. Vorher sagt Filmarr, was weggeht: Ordner, Zahl
  der Dateien, Größe. Über Hermes nur mit dem eigenen Schalter „Löschen über den Agenten
  erlauben“, der aus ist, und erst nach einem Ja im Chat.
- **Einrichtungs-Assistent.** Solange kein Dienst verbunden ist, führt Filmarr nach der Anmeldung
  Schritt für Schritt durch Seerr, Radarr, Sonarr, Jellyfin, die Download-Clients, Prowlarr und
  Bazarr, jeweils mit Test und Webhook, danach durch Hermes (Zugang, Skill zum Herunterladen,
  Rückmeldungen). Er lässt sich überspringen und unter Einstellungen → Verbindungen wieder
  öffnen. Ob er beiseitegelegt wurde, merkt sich Filmarr am Konto.
- **Metriken für Prometheus.** `/metrics` liefert Zahlen zu Jobs, Abgleich, Eingriffen,
  Verbindungen, Speicherplatz und Sicherungen, nur mit dem API-Key und ohne Titel oder Namen.
  Die Betriebsanleitung nennt die Metriken und Beispiele für Alarme.
- **„Nicht mehr angeschaut“** als zweite Ansicht der Seite „Wiedergaben“: Filme, Serien oder
  einzelne Staffeln, die seit Tagen, Wochen oder Monaten niemand (oder eine bestimmte Person)
  geschaut hat, mit dem Platz, den sie belegen, und der Summe darüber. Filter nach nie
  angeschaut, Art, hinzugefügt vor, Mindestgröße und wer es gewünscht hat, sortiert nach Größe,
  zuletzt angeschaut oder hinzugefügt. Alle Filter stehen in der Adresse. Gelöscht wird hier
  nichts.
- **Mehrere Personen im Chat.** Unter Einstellungen → Hermes unterscheidet Filmarr auf Wunsch,
  wer schreibt („Personen unterscheiden“, aus bis zum Einschalten). An der Person steht, ob sie
  über Hermes nichts, nur suchen und anfragen oder alles darf. Anfragen stehen dann in Seerr
  unter ihrem Namen, jede sieht und bricht nur ihre eigenen ab, und wer nicht darf, bekommt eine
  klare Absage. Skill 1.4.0.
- **Leser.** Unter Einstellungen → Anmeldung („Wer darf herein?“) bekommt jede Zeile eine Rolle:
  Admin oder Leser. Leser sehen Übersicht, Titel, Anfragen, Kalender, Aktivität, Eingriffe,
  Untertitel und Statistik, ändern aber nichts; Wiedergaben, Aufräumen, System, Einstellungen
  und Zugangsdaten sehen sie nicht. Der Server lässt Leser nur diese Seiten lesen.
- **Personen.** Unter Einstellungen → Personen fasst Filmarr die Konten einer Person in Seerr,
  Jellyfin und Filmarr zusammen, dazu ihren Namen im Chat. Es schlägt vor, was zusammengehört
  (das Jellyfin-Konto, das Seerr kennt, die gleiche E-Mail-Adresse in Seerr und Keycloak, der
  gleiche Name bei Anmeldung und Jellyfin); übernehmen, anpassen oder von Hand anlegen.
  Anfragen, Titelseite und Wiedergaben zeigen danach den Namen der Person statt der Konten.
- **Rundgang.** Sind Dienste verbunden, zeigt Filmarr einmal in wenigen Karten, wo was liegt:
  Übersicht, Eingriffe, Anfragen, Filme & Serien, Untertitel, Wiedergaben und Einstellungen. Er
  lässt sich überspringen und im Menü des Kontos wieder starten. Ob er gesehen wurde, merkt sich
  Filmarr am Konto.
- **Statistik: Anfragen und Wiedergaben.** Die Seite „Statistik“ zeigt jetzt auch, wer in Seerr
  was angefragt hat und wie lange es bis Jellyfin dauerte (Median, längste Dauer, Verteilung, je
  Person), dazu die meistgesehenen Filme und Serien und was in Jellyfin noch nie jemand
  gestartet hat, am längsten vorhandene zuerst. Konten erscheinen nur als Zahl, ohne Namen. Der
  Zeitraum gilt nun für Downloads, Anfragen und Wiedergaben zusammen.
- **Seite „Statistik“.** Unter „Betrieb“ steht der Bestand in Radarr und Sonarr: Filme, Serien,
  Folgen und belegter Platz, Filme nach Qualität der Datei und Serien nach Qualitätsprofil.
  Darunter, was geladen wurde: Downloads je Tag, Woche oder Monat, getrennt nach Usenet und
  Torrent, mit geladener Größe, Importen und Fehlschlägen. Gezählt wird ab dem Start von Filmarrs
  Abgleich.
- **Untertitel auf der Titelseite.** Fehlen einem Film oder einer Serie Untertitel, zeigt seine
  Seite eine Karte „Untertitel“ mit den fehlenden Sprachen, seit wann, den Folgen je Staffel und
  denselben Knöpfen wie die Seite „Untertitel“: suchen, nur eine Sprache, selbst wählen, Folgen
  zeigen.
- **Hermes lässt Untertitel suchen.** Das Werkzeug `search_subtitles` lässt Bazarr die
  fehlenden Untertitel eines Films oder einer Serie suchen, auch nur einer Staffel, einer Folge
  oder einer Sprache. Es braucht keinen Schalter; selbst wählen bleibt auf der Seite. Der Skill
  für Hermes hat jetzt Version 1.3.0.
- **Seite „Untertitel“.** Unter „Medien“ steht, welchem Film und welcher Serie Untertitel
  fehlen, in welchen Sprachen und seit wann, bei Serien in welchen Staffeln und Folgen. Bazarr
  sucht auf Knopfdruck alles Fehlende, eine Staffel, eine Folge oder nur eine Sprache; für
  Filme und Folgen zeigt „Selbst wählen“ die Treffer der Anbieter mit Sprache, Anbieter und wie
  gut sie passen. Daneben steht, welche Anbieter liefern, welche gesperrt sind und bis wann
  (die Sperren lassen sich aufheben), und woran Bazarr gerade arbeitet.
- Zwei Minuten nach einem Auftrag liest Filmarr die fehlenden Untertitel neu, die Seite zeigt
  das von selbst.
- Die Demo-Welt hat Anbieter, eine Warteschlange, Treffer und Folgen der Serie „Shōgun“ mit
  fehlenden Untertiteln.
- **Wiedergaben mitschreiben.** Filmarr schreibt mit, wer wann welchen Film und welche Folge in
  Jellyfin schaut: aus den laufenden Sitzungen, dem Aktivitätsprotokoll und, wenn eingerichtet,
  dem Webhook-Plugin. Eine Wiedergabe, die mehrere Wege melden, steht einmal da. Der erste Lauf
  übernimmt, was die Konten schon gesehen haben. Abschaltbar, Wiedergaben werden ein Jahr
  behalten (einstellbar). Die Seiten dazu folgen.
- **Seite „Wiedergaben“.** Wer wann was in Jellyfin schaut: was gerade läuft, die Personen mit
  ihrer letzten Wiedergabe und alle Wiedergaben mit Filtern nach Person, Filmen oder Folgen,
  Zeitraum, Titel und Suche. Die Filter stehen in der Adresse.
- **„Läuft gerade“ auf der Übersicht** und **„Gesehen von“ auf der Titelseite**: wer einen Film
  zu Ende gesehen oder wie weit, bei Serien wie viele Folgen und welche zuletzt.
- Unter Einstellungen → Wiedergaben lässt sich das Mitschreiben ausschalten und einstellen, wie
  lange Wiedergaben behalten werden.
- **Wiederherstellen auf der Systemseite.** Eine Sicherung lässt sich jetzt in der Oberfläche
  einspielen: auswählen, bestätigen, Filmarr startet neu und hat danach den Stand der Sicherung.
  Den jetzigen Stand sichert es vorher. Bricht der Start mittendrin ab, macht der nächste dort
  weiter.
- **Sicherung hochladen.** Eine Sicherung von diesem oder einem anderen Filmarr lässt sich
  hochladen; Filmarr prüft sie sofort (Format, Version, Datenbank). So geht auch ein Umzug auf
  einen neuen Host, beschrieben in der Betriebsanleitung.
- **Wochenübersicht.** Einmal pro Woche eine Nachricht über die Benachrichtigungskanäle: was in
  Jellyfin angekommen ist, was seit mehr als einer Woche hängt und was auf eine Entscheidung
  wartet, mit der Person, die es angefragt hat. Einzuschalten unter Einstellungen →
  Benachrichtigungen mit Wochentag und Uhrzeit, dazu „Jetzt eine senden“. Welche Kanäle sie
  bekommen, steht in den Regeln (neue Gruppe „Wochenübersicht“).

### Geändert

- Trifft ein Konto aus Keycloak eine Admin- und eine Leser-Zeile, ist es Admin, egal in welcher
  Reihenfolge die Zeilen stehen.
- **Umleitungen.** Leitet die Adresse eines Dienstes um (meist auf eine Anmeldeseite oder einen
  Proxy davor), melden jetzt alle Verbindungen und Benachrichtigungskanäle dasselbe: „the
  address redirects, check the address and the URL base“. SABnzbd, qBittorrent, Bazarr und
  Keycloak sagten bisher nur, die Antwort sei unlesbar.
- Der Schritt „Untertitel“ der Spur sagt, seit wann er läuft.
- Die Zeile „Untertitel fehlen: de, en:forced“ unter den Fakten der Titelseite ist der Karte
  „Untertitel“ gewichen.
- Die Systemseite sagt bei den Sicherungen, dass nur Admins sie herunterladen können und dass sie
  alle Zugangsdaten enthalten.

### Behoben

- Beim Eingriff „Untertitel fehlen“ stand bei „Von Hand wählen“ statt der Wertung eines
  Treffers 0 oder 1; jetzt steht sie in Prozent.

## 0.1.0 – 2026-12-10

### Neu

- **Titel, Anfragen, Aktivität und Überblick über die API.** Filme und Serien lassen sich
  suchen, filtern und blättern; ein Titel zeigt seine Spur, die Staffeln, die Downloads mit
  Fortschritt und seinen Verlauf. Dazu die Anfragen aus Seerr mit ihrem Stand, die Queue mit
  einem Eintrag je Download, der Verlauf aller Titel und die Zahlen für die Übersicht.
- **Poster.** Filmarr holt jedes Poster einmal von TMDB und hält es selbst vor; der Browser
  fragt nur Filmarr. Ohne Poster gibt es einen Platzhalter.
- **Schneller durch Webhooks.** Melden Radarr, Sonarr, Seerr oder Jellyfin etwas, sieht Filmarr
  es sich wenige Sekunden später an, statt auf den nächsten Takt zu warten. Dazu „Jetzt
  abgleichen“ für einen Titel oder für alles.
- **Abgleich mit den Diensten.** Filmarr liest regelmäßig Radarr, Sonarr, Seerr, Jellyfin,
  Bazarr, SABnzbd und qBittorrent ab, ordnet alles den Filmen und Serien zu und weiß für jeden
  Titel, wo er steht: angefragt, freigegeben, gefunden, lädt, importiert, in Jellyfin,
  Untertitel. Serien zählen je Staffel („12 von 20 Folgen“).
- **Verlauf der Titel.** Neue Anfragen, Freigaben, geladene und importierte Releases,
  fehlgeschlagene Downloads, neue Titel in Jellyfin und vollständige Untertitel stehen im
  Verlauf, jeder Schritt genau einmal, und lassen sich als Benachrichtigung abonnieren.
- **Demo-Modus.** Mit `FILMARR_DEMO=1` läuft Filmarr ohne einen einzigen echten Dienst gegen eine
  nachgebaute Welt aus Filmen und Serien in allen Lagen.
- **Bazarr.** Filmarr kann mit Bazarr sprechen: fehlende Untertitel von Filmen und Folgen,
  Stand einzelner Titel, Zähler, gesperrte Anbieter, Verlauf, Sprachen und Sprachprofile. Es
  kann die Suche anstoßen und einen Treffer von Hand laden. Zu sehen ist davon noch nichts,
  die Seiten folgen. Geprüft mit Bazarr 1.6.2, Einzelheiten in `docs/bazarr.md`.
- **Benachrichtigungen.** Filmarr meldet den Admins, was im Verlauf geschieht: per Web-Push,
  E-Mail, Matrix, ntfy oder Webhook (JSON oder Discord). Jeder Kanal lässt sich mit einer
  echten Testnachricht prüfen und je Gruppe wählen, worüber er Bescheid gibt (Verfügbar,
  Freigabe, Eingriff, Dienste, Fehler, Alltägliches). Die Texte gibt es auf Deutsch und
  Englisch. Jede Zustellung steht im Protokoll, fehlgeschlagene werden bis zu fünfmal
  wiederholt. Fehlgeschlagene Aufgaben von Filmarr werden selbst zur Nachricht. Eingestellt
  wird alles unter Einstellungen → Benachrichtigungen, dort stehen auch die Geräte für Web-Push
  und das Protokoll mit Filter „Fehlgeschlagen“.
- **SABnzbd, qBittorrent und Prowlarr.** Filmarr kann beide Download-Clients lesen und dort
  eingreifen: Downloads mit einem gemeinsamen Zustand für Usenet und Torrents, Fortschritt,
  Geschwindigkeit, Quellen und Verhältnis, Pausieren, Fortsetzen und Entfernen, bei SABnzbd auch
  das Wiederholen fehlgeschlagener Downloads. Eingriffe gehen nur an die Kategorien von Radarr
  und Sonarr. Von Prowlarr kennt Filmarr die Systemprüfung, die Indexer mit Sperre und Grund,
  die Statistik und die angebundenen Anwendungen und kann Indexer testen lassen. In der
  Oberfläche ist davon noch nichts zu sehen, die Verbindungen und Seiten dazu folgen.
- **Anfragen in der Demo.** Mit `FILMARR_DEMO=1` findet die Demo-Seerr fünf Titel, die noch
  niemand angefragt hat. Hermes kann sie über `/mcp` anfragen, und jeder geht seinen eigenen
  Weg: kommt an, Download schlägt fehl, Import hängt, nichts gefunden.
- **Seite „Eingriffe“.** Unter „Betrieb“ steht, was auf dich wartet: eine Karte je Eingriff mit
  Poster, Grund in einem Satz und höchstens drei Knöpfen, deren Aufschrift die Folge sagt. Der
  Rest steht hinter „…“, dazu Zurückstellen und Übergehen. Vor dem Laden eines anderen Releases
  zeigt die Seite die Treffer der Suche mit Ablehnungsgrund und sagt, welcher Download vorher
  entfernt wird; vor dem Import die Dateien und als was sie importiert werden. Entfernen braucht
  einen zweiten Klick.
- Die Zahl der offenen Eingriffe steht in der Seitenleiste, die am längsten wartenden auf der
  Übersicht, die Eingriffe eines Titels auf seiner Seite.
- Neuer Reiter „Eingriffe“ in den Einstellungen für die Zeiten, ab wann etwas ein Eingriff ist.
- Die Demo-Welt zeigt Eingriffe fast aller Anlässe, auch einen knappen Stammordner, einen
  gesperrten Indexer, Treffer der Suche und die Dateien eines hängenden Imports.
- **Eingriffe.** Filmarr erkennt von selbst, was ohne einen Menschen nicht weitergeht: ein
  Import, der hängt, ein fehlgeschlagener oder stehender Download, ein Titel, für den nichts
  gefunden wird, eine Anfrage, die auf Freigabe wartet oder fehlschlug, ein Titel, der nicht in
  Jellyfin ankommt, fehlende Untertitel, ein gestörter Dienst (Verbindung, Health-Meldung,
  gesperrter Indexer, wenig Platz). Jeder Eingriff sagt den Grund in einem Satz und erledigt sich
  von selbst, wenn die Ursache weg ist. Er lässt sich zurückstellen oder übergehen.
- Die Möglichkeiten eines Eingriffs laufen direkt im Dienst: importieren, erneut versuchen,
  anderes Release laden, sperren und neu suchen, entfernen, erneut suchen, freigeben, ablehnen,
  Bibliothek scannen, Untertitel suchen oder wählen, Verbindung oder Indexer prüfen. „Anderes
  Release laden“ geht auch, wenn noch ein Download des Titels in der Queue steht: der wird
  vorher entfernt und gesperrt, und Filmarr sagt das, bevor jemand wählt.
- Wann ein Download „steht“, nach wie vielen Stunden „nichts gefunden“ gilt und ab wie wenig
  freiem Platz gewarnt wird, ist einstellbar.
- Neue Eingriffe benachrichtigen in der Gruppe „Eingriff nötig“.
- **Filme & Serien.** Eine neue Seite zeigt alle Filme und Serien aus Radarr, Sonarr, Seerr und
  Jellyfin als Poster-Kacheln oder als Liste, mit Suche, Filter nach Art und Stand und dem Stand
  jedes Titels in einem Wort.
- **Seite eines Titels.** Jeder Film und jede Serie hat eine Seite mit der Spur von der Anfrage
  bis zu den Untertiteln, dem laufenden Download, bei Serien den Staffeln samt Folgen aus Sonarr,
  den Anfragen, dem Verlauf und Links nach Seerr, Radarr oder Sonarr und Jellyfin.
- **Anmeldung.** Filmarr ist ab dem ersten Start geschützt. Der Admin-Zugang wird mit einem
  Einrichtungscode aus dem Log angelegt, dazu gibt es einen API-Key für Skripte und die
  Anmeldung über Keycloak. Wer über Keycloak Admin ist, legt eine Zuordnung von Gruppen oder
  Rollen fest; alle anderen sehen „Kein Zugriff“.
- **Einstellungen und Zugangsdaten.** Einstellungen stehen in der Datenbank, Zugangsdaten
  verschlüsselt mit einem Schlüssel in `/config/secret.key`. Sie erscheinen weder in der API
  noch im Log.
- **Jobs und Zeitplaner.** Wiederkehrende und länger laufende Aufgaben laufen als gespeicherte
  Jobs, überstehen Neustarts und werden bei Fehlern mit wachsendem Abstand wiederholt.
- **Sicherung.** Filmarr sichert Datenbank und Schlüssel täglich nach `/config/backups` und
  behält die letzten sieben. `filmarr backup`, `filmarr backups` und `filmarr restore` gibt es
  auf der Kommandozeile.
- **Verlauf.** Wichtige Schritte stehen mit Zeitpunkt und Auslöser im Verlauf
  (`/api/v1/events`).
- **Neustart ohne Container-Neustart** über die API (`POST /api/v1/system/restart`).
- **Grundgerüst.** Filmarr startet als ein Container (`ghcr.io/opa3/filmarr`, Port 8586,
  einziger Ordner `/config`), legt seine Datenbank an, meldet sich unter `/healthz` und liefert
  eine erste Seite im Aussehen „Graphit“ aus, hell und dunkel, Deutsch und Englisch.
- **Hermes Agent.** Filmarr ist ein MCP-Server unter `/mcp` mit eigenem Token. Hermes sucht
  darüber Filme und Serien, sagt, ob sie schon in Jellyfin, schon angefragt oder anfragbar
  sind, fragt sie auf Ja in Seerr an und bricht eigene Anfragen ab. Alle Anfragen laufen unter
  einem festen Seerr-Konto und sind sofort freigegeben. Dazu sagt Hermes, ob die Dienste
  erreichbar sind.
- **Einstellungen → Hermes.** Schalter, Sprache der Antworten, Seerr-Konto aus der Liste von
  Seerr, Token, Adresse und fertiger Eintrag für die `config.yaml` von Hermes zum Kopieren.
  Anleitung und Skill für Hermes stehen in `docs/hermes.md` und `docs/hermes/SKILL.md`.
- **Hermes weiß, wo die Titel stehen.** Fünf neue Werkzeuge für den Agenten: die Anfragen mit
  ihrem Stand, der Stand eines Films oder einer Serie mit Staffeln und Download, was gerade
  lädt, was in den letzten Tagen in Jellyfin angekommen ist und was bald erscheint.
- **Rückmeldungen an Hermes.** Filmarr meldet Hermes von selbst, wenn ein Film oder die
  angefragten Staffeln in Jellyfin sind, neue Folgen da sind, eine Anfrage abgelehnt wurde, ein
  Download oder eine Anfrage fehlschlägt und wenn ein Dienst ausfällt oder wieder da ist.
  Gemeldet wird, was Hermes selbst angefragt hat oder wonach er gefragt wurde; auf Wunsch jede
  Anfrage in Seerr. Die Nachrichten sind signiert und gehen über eine Route der
  Webhook-Plattform von Hermes direkt in den Chat.
- **Einstellungen → Hermes.** Schalter „Rückmeldungen senden“ und „Alle Anfragen melden“,
  Adresse der Route, Secret (von Filmarr erzeugt, einmal angezeigt, verschlüsselt gespeichert),
  fertiger Eintrag für die `config.yaml` von Hermes und „Rückmeldung testen“. Der Skill für
  Hermes kennt die neuen Werkzeuge (Version 1.1.0).
- **Jellyfin.** Filmarr kann Jellyfin lesen: welche Filme, Serien und Folgen wirklich
  angekommen sind (mit den Kennungen von TMDB, TVDB und IMDb), was zuletzt hinzugefügt wurde,
  wer gerade schaut und wer was gesehen hat. Dazu kann es einen Scan der Bibliothek anstoßen
  und Nachrichten des Webhook-Plugins von Jellyfin lesen. Sichtbar wird das mit den Seiten,
  die darauf aufbauen. Einrichtung und offene Punkte stehen in `docs/jellyfin.md`.
- **Live-Aktualisierung.** Übersicht, Anfragen, Aktivität und die Seite eines Titels zeigen neue
  Anfragen, Downloads, Fortschritt und Ankünfte von selbst, ohne Neuladen.
- **Als App hinzufügen.** Filmarr lässt sich auf dem Handy zum Home-Bildschirm hinzufügen und
  öffnet dann als eigene App mit eigenem Symbol. Auf dem iPhone ist das nötig, damit Web-Push
  ankommt.
- **Oberfläche.** Filmarr hat einen Rahmen mit Seitenleiste, am Handy mit einer Leiste zum
  Schieben, ein Feld „Suchen oder springen“ (Strg+K) und ein Kontomenü mit Sprache (Deutsch,
  Englisch), Design (hell, dunkel, wie das System) und Abmelden.
- **Anmeldeseite.** Erster Start mit dem Code aus dem Log, lokale Anmeldung, Anmeldung über
  Keycloak und eine Seite „Kein Zugriff“ für Konten, die nicht als Admin zugeordnet sind.
- **Einstellungen.** Unter „Allgemein“ die Adresse von Filmarr, unter „Anmeldung“ Keycloak mit
  „Verbindung testen“, die Zuordnung, wer Admin ist, das Passwort des lokalen Zugangs, der
  API-Key und „Überall abmelden“.
- **Systemseite.** Version, Laufzeit und Neustart, wiederkehrende Aufgaben, die letzten Jobs mit
  Wiederholen und Abbrechen, Sicherungen zum Anlegen, Herunterladen und Löschen und die letzten
  Zeilen des Protokolls.
- **Übersicht.** Noch ein Platzhalter, der zu den Einstellungen führt, bis Dienste verbunden
  sind.
- **Anleitung für den Probebetrieb** (`docs/probebetrieb.md`): in welcher Reihenfolge Filmarr
  auf YAMS in Betrieb geht und was nach jedem Schritt zu sehen ist, dazu alle Punkte, die sich
  erst an den echten Diensten zeigen, nach Dienst sortiert.
- **Abnahme je Meilenstein** (`docs/abnahme.md`): Checklisten für M0 bis M3, M4 bis M6 als
  Gerüst.
- **Titel und Webhooks bei Radarr und Sonarr.** Filmarr kann Filme und Serien nachschlagen,
  hinzufügen, ihre Überwachung ändern und sie entfernen. Dateien werden dabei nur gelöscht,
  wenn das ausdrücklich verlangt ist. Außerdem versteht Filmarr die Webhook-Meldungen beider
  Dienste und kann den Webhook dort selbst eintragen. Sichtbar wird das mit den Verbindungen.
- **Radarr und Sonarr.** Filmarr kann beide Dienste lesen und dort eingreifen: Filme, Serien
  und Episoden, die Queue mit dem Grund, warum ein Download hängt, Verlauf, Fehlendes, Kalender,
  Suche, interaktive Suche, manueller Import und Sperrliste. In der Oberfläche ist davon noch
  nichts zu sehen, die Verbindungen und Seiten dazu folgen.
- **Seerr.** Filmarr kann Seerr lesen und dort handeln: Anfragen mit ihrem Stand und Zählern,
  Suche nach Filmen und Serien, Details mit Staffeln, neue Anfragen im Namen einer Person,
  freigeben, ablehnen, erneut versuchen und löschen, die Personen in Seerr, gemeldete Probleme
  und der Webhook, über den Seerr Filmarr Bescheid gibt. In der Oberfläche ist davon noch
  nichts zu sehen, die Verbindungen und Seiten dazu folgen.
- **Meldungen der Dienste auf der Systemseite.** Was Radarr, Sonarr, Prowlarr und Bazarr in
  ihrer eigenen Prüfung melden, steht jetzt an einer Stelle, mit Stufe, Text und Link ins Wiki
  des Dienstes. „Jetzt prüfen“ fragt sofort nach.
- **Speicherplatz auf der Systemseite.** Freier Platz der Wurzelordner von Radarr und Sonarr und
  der Download-Ordner von SABnzbd und qBittorrent, mit Balken; knapper Platz ist markiert.
- **Übersicht.** Die Startseite zeigt unter dem Stand der Dienste, was auf eine Freigabe wartet,
  was gerade lädt, was hängt und was zuletzt in Jellyfin angekommen ist, jeweils mit dem Weg zur
  passenden Seite.
- **Anfragen.** Eine neue Seite zeigt alle Anfragen aus Seerr mit Person und Stand, mit Filtern
  für wartet, in Arbeit, da und Problem. Wartende Anfragen lassen sich direkt freigeben oder mit
  Grund ablehnen, auch auf der Übersicht und auf der Seite eines Titels.
- **Aktivität.** Eine neue Seite zeigt die Downloads aus SABnzbd und qBittorrent in einer Liste
  mit Titel, Fortschritt und Geschwindigkeit, darunter den Verlauf aller Filme und Serien mit
  Filtern.
- **Seite „Verbindungen“.** Unter Einstellungen → Verbindungen hat jeder Dienst eine Karte mit
  Stand, gemeldeter Version, letzter Prüfung und letztem Fehler. Eingerichtet und geändert wird
  im Dialog, „Verbindung testen“ geht vor dem Speichern. Jede Karte sagt, wofür Filmarr den
  Dienst braucht und wo sein API-Key steht. Löschen wird erst angeboten, wenn die Verbindung
  abgeschaltet ist.
- **Webhook per Knopf.** „In Radarr eintragen“ (ebenso Sonarr und Seerr) richtet den Webhook im
  Dienst ein; ein früherer Eintrag von Filmarr wird ersetzt, Seerrs Webhook nur nach Rückfrage.
  Für Jellyfin zeigt die Karte Adresse und Kopfzeile zum Kopieren.
- **Stand der Dienste** auf der Übersicht und der Systemseite.
- **Verbindungen.** Jeder Dienst (Seerr, Radarr, Sonarr, SABnzbd, qBittorrent, Prowlarr,
  Jellyfin, Bazarr) lässt sich als Verbindung anlegen, testen, ändern, abschalten und löschen,
  je Dienst genau eine. Zugangsdaten werden verschlüsselt gespeichert und nie wieder angezeigt.
- **Überwachung der Dienste.** Filmarr prüft alle zwei Minuten, ob die Dienste erreichbar sind
  und Filmarr hereinlassen, merkt sich die gemeldete Version und schreibt in den Verlauf, wenn
  ein Dienst ausfällt oder wiederkommt. Ein Dienst, der nicht antwortet, wird seltener gefragt.
- **Webhooks.** Radarr, Sonarr, Seerr und Jellyfin (mit dem Webhook-Plugin) können Filmarr unter
  `/api/hooks/<dienst>` von sich aus Bescheid geben. Sie weisen sich mit einem Geheimnis je
  Verbindung aus, das in der Kopfzeile `Authorization` kommt, nie in der Adresse.
- **Seite „Kalender“.** Unter „Medien“ steht, welche Filme und Folgen erscheinen, als Monat oder
  als Liste, für Filme, Serien oder beides. Filme stehen mit Kinostart, digitalem Termin und Disc
  je einmal, Folgen mit Uhrzeit, mehrere Folgen auf einmal als ein Eintrag. Jeder Eintrag sagt, ob
  er noch erscheint, im Kino ist, fehlt, lädt (mit Fortschritt und Problem) oder da ist, mit Link
  zum Titel und nach Jellyfin.
- Radarr und Sonarr werden für den Kalender gefragt und ihre Antwort 15 Minuten lang wieder
  benutzt; antwortet einer nicht, zeigt die Seite den anderen und sagt, wer fehlt.
- Die Demo-Welt hat Kinostarts, digitale und Disc-Termine und wöchentliche Folgen, damit der
  Kalender jeden Stand zeigt.

### Geändert

- Freigeben und Ablehnen einer Anfrage liegt jetzt im Kern von Filmarr, damit Eingriffe und
  Hermes dasselbe tun wie die Seite „Anfragen“. Für die Seite ändert sich nichts.
- Die Installationsdoku führt auf YAMS Schritt für Schritt von `yams start filmarr` über
  `requests.example.com`, Keycloak und die acht Dienste bis zu Hermes, mit dem, was der
  Reverse-Proxy durchlassen muss.

### Behoben

- Nach einem Import zählte die Spur einer Serie bis zu 30 Minuten lang die alten Dateien, so
  dass dort etwa „In Jellyfin 19 von 13“ stand. Filmarr liest Film oder Serie jetzt gleich nach
  dem Import neu.
- In der Demo spielte jeder Neustart die ersten Minuten noch einmal, und dieselben Folgen kamen
  zweimal in Jellyfin an. Die Demo-Welt behält jetzt ihre Zeit.
- Endet der Text eines Dienstes mit einem Fragezeichen, steht im Grund kein Punkt mehr dahinter.
