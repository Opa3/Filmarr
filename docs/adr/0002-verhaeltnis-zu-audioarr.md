# 0002 – Verhältnis zu AudioARR: kopieren statt teilen

Datum: 09.12.2026 · Stand: angenommen

## Ausgangslage

Filmarr entsteht nach dem Vorbild von AudioARR. Ein großer Teil des Unterbaus ist nicht
hörbuch-spezifisch: Konfiguration, Logging, Datenbank und Migrationen, Einstellungen mit
verschlüsselten Zugangsdaten, Anmeldung, Jobs, Sicherung, der Rahmen der Oberfläche, Dockerfile
und CI.

## Entscheidung

Filmarr übernimmt diese Bausteine einmal als Kopie (umbenannt, auf das Nötige gekürzt) und
entwickelt sie danach selbstständig weiter. Es gibt keine gemeinsame Bibliothek und keine
Abhängigkeit zwischen den beiden Repositories.

## Begründung

- Eine gemeinsame Bibliothek müsste eigens veröffentlicht und versioniert werden. Jede Änderung
  am Unterbau beträfe dann zwei Anwendungen und zwei Releases.
- Die beiden Anwendungen laufen auseinander: AudioARR hat eine Request-App, Rollen und Rechte
  und einen Import in eine Bibliothek. Filmarr hat nur einen Admin-Bereich und fasst keine
  Dateien an. Geteilter Code müsste beides können.
- Kopieren hält beide klein. Was Filmarr nicht braucht, ist gar nicht erst da.

## Folgen

- Verbesserungen am Unterbau wandern nicht von selbst von einem Projekt ins andere. Wer in
  einem etwas Grundsätzliches behebt, prüft, ob das andere denselben Fehler hat.
- In `Opa3/AudioARR` ändert Filmarr nichts.
- Bewusst anders als in AudioARR:
  - Module melden sich selbst an ([architektur.md](../architektur.md#module-melden-sich-selbst-an)),
    weil an Filmarr mehrere Threads gleichzeitig bauen.
  - Das Änderungsprotokoll entsteht aus Schnipseln in `changelog.d/`.
  - Nur Admins kommen in die Oberfläche und an die API; es gibt keine Request-App.
  - Die Migrationskette beginnt neu bei `0001`.
