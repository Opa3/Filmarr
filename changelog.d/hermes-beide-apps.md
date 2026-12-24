### Neu

- **Hermes kann in Filmarr und AudioARR gleich viel.** Der gemeinsame Skill `medien` (1.1.0)
  beantwortet „Was ist neu?“, „Was kommt?“, „Was lädt gerade?“ und „Läuft alles?“ für beide Apps
  mit denselben Werkzeugen und nennt in beiden, wer schreibt, sobald „Personen unterscheiden“ dort
  an ist. Dafür braucht es die AudioARR-Version mit dem Skill `audioarr` 1.4.0. Die Skills
  `medien` und `filmarr` (1.7.0) neu nach Hermes kopieren, danach `/reset`
  ([docs/hermes.md](docs/hermes.md#gemeinsamer-skill-für-filme-serien-und-hörbücher)).
- Hermes findet eine Anfrage nach dem Titel (`list_requests` mit `query`).

### Geändert

- Mit „Eingriffe über den Agenten erlauben“ bricht Hermes auf Wunsch jede offene Anfrage ab,
  nicht nur eigene; unterscheidet er Personen, nur für einen Admin.
