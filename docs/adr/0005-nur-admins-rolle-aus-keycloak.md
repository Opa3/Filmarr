# 0005 – Nur Admins, die Rolle kommt aus einer Zuordnung in Keycloak

Datum: 09.12.2026 · Stand: angenommen, ergänzt durch [0006](0006-leser-mit-liste-erlaubter-routen.md) (Leser)

## Ausgangslage

Filmarr hat kein Wunsch-Portal: Gewünscht wird in Seerr.
Damit entfällt alles, wofür AudioARR Nutzer, Gäste, Rechte je Rolle und Grenzen je Person
braucht. Übrig bleibt eine Verwaltungsoberfläche, über die sich Dienste steuern lassen. Später
kann eine Rolle dazukommen, die nur lesen darf (Unterprojekt FP-22).

## Entscheidung

- In die Oberfläche und an alles unter `/api` kommen nur Admins. Das erzwingt eine Stelle
  (`api/security.py`) für alle Routen, auch für die, die später dazukommen.
- Der lokale Zugang und der API-Key sind immer Admin.
- Wer über Keycloak kommt, ist Admin, wenn eine Zuordnung es sagt: eine Liste aus Gruppe oder
  Keycloak-Rolle und der Rolle in Filmarr. Die erste passende Zeile entscheidet. Ohne passende
  Zeile gibt es keine Sitzung, die Anmeldeseite zeigt „Kein Zugriff“. Ohne jede Zuordnung kommt
  über Keycloak niemand herein.
- Die Rolle wird bei jeder Anfrage aus den Gruppen und Rollen der Sitzung neu bestimmt.
- Wer über Keycloak angemeldet ist, kann die Zuordnung nicht so ändern, dass er selbst
  herausfällt.

## Begründung

- Einschalten von Keycloak allein öffnet Filmarr für niemanden. Bei einem Realm, in dem auch
  Familie und Freunde Konten haben, wäre „jeder aus dem Realm ist Admin“ die falsche Vorgabe.
- Eine entfernte Zuordnung wirkt sofort, nicht erst, wenn eine Sitzung nach 30 Tagen abläuft.
- Eine Stelle für den Schutz statt eines Vermerks an jeder Route: Ein neuer Router kann den
  Schutz nicht vergessen. Ein Test geht alle Routen durch.

## Folgen

- Die Rolle steht schon in jeder Zuordnung, in jeder Sitzung und in der Tabelle `users`
  (`core/roles.py`). Eine zweite Rolle braucht einen neuen Wert und die Entscheidung, welche
  Routen sie sehen darf, aber keine neue Art, Anmeldungen zu speichern.
- Kommt diese Rolle, reicht „Admin oder nichts“ in `api/security.py` nicht mehr: Dann bekommt
  jede Route, die Nicht-Admins sehen dürfen, einen Vermerk, und der Test über alle Routen
  prüft ihn mit.
- Gruppen und Rollen stehen in der Sitzung, so wie sie bei der Anmeldung im ID-Token standen.
  Nimmt man jemanden in Keycloak aus einer Gruppe, wirkt das erst mit seiner nächsten
  Anmeldung („Überall abmelden“ erzwingt sie).
- Eine Seite, auf der man Personen verwaltet, gibt es nicht. Die Tabelle `users` hält nur fest,
  wer sich angemeldet hat.
