# 0003 – CI-Prüfungen laufen im Docker-Build, ein Job pro Lauf

Datum: 09.12.2026 · Stand: angenommen

## Ausgangslage

Die CI läuft auf GitHubs eigenen Runnern. Jobs teilen dort keinen Docker-Cache. Ein Job soll
außerdem nichts auf dem Runner installieren und nichts hinterlassen.

Nachtrag: Ursprünglich sollte die CI auch auf einen selbst gehosteten Runner umziehen können.
Das entfällt, weil ein öffentliches Repository keinen solchen Runner benutzen soll; der Job
läuft fest auf `ubuntu-latest` ([CI-Regeln](../ci.md)).

## Entscheidung

- Formatierung, Linting, Typprüfung und Tests sind Stufen des Dockerfiles (Ziel `check`). Der
  CI-Job ruft nur `docker build` auf. Dasselbe Kommando läuft lokal.
- Ein Lauf hat einen einzigen Job: prüfen, Image bauen, Start-Test, und auf `main` und Tags das
  Hochladen genau dieses Images. Für Pull Requests und für `main` gibt es je einen Job mit
  denselben Schritten, damit nur der zweite Pakete schreiben darf.
- Der Job läuft auf `ubuntu-latest`.

## Begründung

- Auf dem Runner wird nichts installiert, weder Python noch Node. Der Build schreibt nichts in
  das Arbeitsverzeichnis.
- CI und lokale Prüfung sind identisch, es gibt keine zweite Beschreibung der Werkzeuge.
- BuildKit führt Backend- und Frontend-Prüfung parallel aus.
- Ein Job statt dreien: Der Bau des Images nutzt den Cache der Prüfung, und veröffentlicht wird
  das geprüfte Image, kein neu gebautes.

## Folgen

- Testausgaben stehen im Build-Protokoll (`--progress=plain`).
- Tests, die laufende Nebendienste brauchen, passen nicht in einen Build. Sie bekämen einen
  eigenen Schritt mit eindeutig benannten Containern ([CI-Regeln](../ci.md)).
- Ohne Cache zwischen den Läufen lädt jeder Lauf auf GitHubs Runnern die Basis-Images und
  Pakete neu. Ein Build-Cache über Läufe hinweg bräuchte weitere fremde Actions; er kommt erst,
  wenn die Läufe zu lang werden.
