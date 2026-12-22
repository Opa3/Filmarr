# 0006 – Leser: eine Liste erlaubter Leseaufrufe statt eines Vermerks an jeder Route

Datum: 10.12.2026 · Stand: angenommen · ergänzt [0005](0005-nur-admins-rolle-aus-keycloak.md)

## Ausgangslage

FP-22 bringt eine zweite Rolle: Leser schauen sich Filmarr an und ändern nichts. Zugangsdaten
der Verbindungen und die Wiedergaben anderer sehen sie nicht.
[0005](0005-nur-admins-rolle-aus-keycloak.md) hatte für diesen Fall einen Vermerk an jeder Route
vorgesehen, die Nicht-Admins sehen dürfen.

## Entscheidung

- Die Rolle `reader` kommt wie `admin` aus der Zuordnung in Keycloak. Eine Admin-Zeile gewinnt
  über eine Leser-Zeile, unabhängig von der Reihenfolge.
- `api/security.py` hält eine Liste `READER_ROUTES` (Methode und Pfad als regulärer Ausdruck).
  Ein Leser bekommt nur Antworten auf diese Aufrufe, alles andere beantwortet die Middleware
  mit 403, bevor eine Route läuft. Die Liste enthält Leseaufrufe und als einzige Ausnahme
  `POST /api/v1/account/seen`.
- Die Oberfläche blendet für Leser die Seiten ohne `readers: true` und jeden ändernden Knopf
  aus (`access.readOnly`). Das ist Bequemlichkeit, kein Schutz.

## Begründung

- Wie in 0005 bleibt es bei einer Stelle: Eine neue Route ist für Leser zu, bis jemand sie
  ausdrücklich öffnet. Ein Vermerk an jeder Route hätte die Gefahr umgedreht (vergessen =
  offen, wenn der Vermerk „nur Admins“ heißt) oder jede Route angefasst.
- Die Liste ist klein (etwa 15 Einträge) und an einer Stelle lesbar. Ein Test vergleicht sie
  mit allen Routen der App: Er schlägt fehl, wenn ein Leser eine Route erreicht, die nicht in
  der Liste des Tests steht.

## Folgen

- Eine neue Seite für Leser braucht drei Schritte: `readers: true` im Seiteneintrag, ihre
  Leseaufrufe in `READER_ROUTES` und im Test, ändernde Knöpfe hinter `access.readOnly`
  ([personen.md](../personen.md#für-andere-bereiche)).
- Antworten, die Leser bekommen, dürfen keine Zugangsdaten und keine Wiedergaben enthalten.
  Wer eine dieser Routen erweitert, muss das mit bedenken.
