# Entscheidungen

Kurze Protokolle der Architekturentscheidungen (Architecture Decision Records). Eine Datei pro
Entscheidung, fortlaufend nummeriert. Entscheidungen werden nicht umgeschrieben: Wer eine
ändert, legt eine neue Datei an und verweist in der alten darauf.

| Nr. | Entscheidung | Stand |
| --- | --- | --- |
| [0001](0001-tech-stack.md) | Tech-Stack: Python/FastAPI, SQLite, Svelte 5, ein Container | angenommen |
| [0002](0002-verhaeltnis-zu-audioarr.md) | Verhältnis zu AudioARR: kopieren statt teilen | angenommen |
| [0003](0003-ci-im-docker-build.md) | CI-Prüfungen laufen im Docker-Build, ein Job pro Lauf | angenommen |
| [0004](0004-module-melden-sich-selbst-an.md) | Module melden sich selbst an, statt in gemeinsamen Listen zu stehen | angenommen |
| [0005](0005-nur-admins-rolle-aus-keycloak.md) | Nur Admins, die Rolle kommt aus einer Zuordnung in Keycloak | angenommen, ergänzt durch 0006 |
| [0006](0006-leser-mit-liste-erlaubter-routen.md) | Leser: eine Liste erlaubter Leseaufrufe statt eines Vermerks an jeder Route | angenommen |
