# Schnipsel für das Änderungsprotokoll

Jeder Pull Request, der für Benutzung oder Betrieb etwas ändert, legt hier **eine** Datei an:
`changelog.d/<kurzname>.md`, zum Beispiel `changelog.d/verbindungen.md`. `CHANGELOG.md` selbst
fasst niemand an. So stoßen parallele Pull Requests nicht an derselben Stelle zusammen.

## Form

```markdown
### Neu

- **Verbindungen.** Radarr, Sonarr und die anderen Dienste lassen sich unter Einstellungen →
  Verbindungen eintragen und testen.

### Behoben

- Die Systemseite zeigte nach einem Neustart keine Jobs.
```

- Überschriften: nur `### Neu`, `### Geändert`, `### Behoben`, jede höchstens einmal.
- Darunter eine Liste, jeder Eintrag beginnt mit `- `. Auf Deutsch, in ganzen Sätzen, aus Sicht
  dessen, der Filmarr benutzt oder betreibt.
- Der Dateiname besteht aus Kleinbuchstaben, Ziffern und Bindestrichen.
- Reine Umbauten, Tests und CI brauchen keinen Schnipsel.

Die CI prüft die Form (`scripts/changelog.py check`, Teil von `docker build --target check .`).

## Beim Release

```sh
python scripts/changelog.py preview          # was im nächsten Abschnitt stünde
python scripts/changelog.py release 0.2.0    # schreibt den Abschnitt, löscht die Schnipsel
```

Das gehört in den Pull Request, der die Version erhöht ([docs/betrieb.md](../docs/betrieb.md#image-und-versionen)).
