/** Der Einrichtungs-Assistent (/setup): die Dienste der Reihe nach, dann Hermes. */
const messages = {
	'setup.title': 'Filmarr einrichten',
	'setup.close': 'Assistent schließen',
	'setup.open': 'Einrichtungs-Assistent öffnen',
	'setup.offer': 'Lieber Schritt für Schritt?',
	'setup.steps.label': 'Schritte der Einrichtung',
	'setup.progress': 'Schritt {step} von {total}',
	'setup.back': 'Zurück',
	'setup.next': 'Weiter',
	'setup.skip': 'Überspringen',
	'setup.start': 'Los geht’s',
	'setup.finish': 'Zur Übersicht',
	'setup.mark.done': 'eingerichtet',
	'setup.mark.failing': 'nicht erreichbar',
	'setup.mark.some': 'zum Teil eingerichtet',

	'setup.step.welcome': 'Willkommen',
	'setup.step.seerr': 'Seerr',
	'setup.step.radarr': 'Radarr',
	'setup.step.sonarr': 'Sonarr',
	'setup.step.jellyfin': 'Jellyfin',
	'setup.step.downloads': 'Download-Clients',
	'setup.step.prowlarr': 'Prowlarr',
	'setup.step.bazarr': 'Bazarr',
	'setup.step.hermes': 'Hermes: Zugang',
	'setup.step.skill': 'Hermes: Skill',
	'setup.step.reports': 'Hermes: Rückmeldungen',
	'setup.step.done': 'Fertig',

	'setup.welcome.title': 'Willkommen bei Filmarr',
	'setup.welcome.text':
		'Filmarr verbindet sich mit deinen Diensten für Filme und Serien und mit Hermes. Der Assistent geht sie der Reihe nach durch. Was du nicht nutzt oder später einrichten willst, überspringst du.',
	'setup.welcome.need': 'Was du brauchst',
	'setup.welcome.address':
		'Die Adresse jedes Dienstes, so wie Filmarr ihn erreicht. Im selben Docker-Netz reicht der Name des Containers, etwa http://radarr:7878.',
	'setup.welcome.apiKey':
		'Den API-Key jedes Dienstes. Wo du ihn findest, sagt der Assistent beim Dienst.',
	'setup.welcome.hermes': 'Für Hermes: Zugriff auf seine config.yaml und seinen Ordner für Skills.',
	'setup.welcome.safe': 'Was Filmarr in deinen Diensten ändert',
	'setup.welcome.safe.text':
		'Nur, was ein Knopf ausdrücklich sagt, etwa „In Radarr eintragen“ für den Webhook. „Verbindung testen“ und „Anlegen“ fragen den Dienst nur, ändern dort aber nichts.',
	'setup.welcome.later':
		'Du kannst den Assistenten jederzeit schließen. Unter Einstellungen → Verbindungen öffnest du ihn wieder.',

	'setup.seerr.title': 'Seerr verbinden',
	'setup.seerr.text':
		'In Seerr landen die Wünsche, auch die von Hermes. Nach dem Anlegen trägt „In Seerr eintragen“ Filmarrs Webhook ein, dann meldet Seerr neue Anfragen sofort.',
	'setup.radarr.title': 'Radarr verbinden',
	'setup.radarr.text':
		'Radarr sucht und lädt die Filme. Nach dem Anlegen trägt „In Radarr eintragen“ Filmarrs Webhook ein, dann meldet Radarr Downloads und Importe sofort.',
	'setup.sonarr.title': 'Sonarr verbinden',
	'setup.sonarr.text':
		'Sonarr sucht und lädt die Serien. Nach dem Anlegen trägt „In Sonarr eintragen“ Filmarrs Webhook ein, dann meldet Sonarr Downloads und Importe sofort.',
	'setup.jellyfin.title': 'Jellyfin verbinden',
	'setup.jellyfin.text':
		'Jellyfin spielt ab. Filmarr liest Bibliothek und Wiedergaben auch ohne Plugin, nur etwas später. Mit dem Webhook-Plugin meldet Jellyfin neue Titel und Wiedergaben sofort.',
	'setup.downloads.title': 'Download-Clients verbinden',
	'setup.downloads.text':
		'SABnzbd lädt aus dem Usenet, qBittorrent lädt Torrents. Richte ein, was du benutzt. Filmarr kümmert sich nur um die Kategorien für Filme und Serien.',
	'setup.prowlarr.title': 'Prowlarr verbinden',
	'setup.prowlarr.text':
		'Ohne Prowlarr fehlt Filmarr nur der Blick auf die Indexer: welche gesperrt sind oder Fehler melden.',
	'setup.bazarr.title': 'Bazarr verbinden',
	'setup.bazarr.text':
		'Ohne Bazarr fehlen nur die Untertitel: welche fehlen, und die Suche danach.',

	'setup.jellyfin.plugin.title': 'Webhook-Plugin in Jellyfin (wahlweise)',
	'setup.jellyfin.plugin.text':
		'Ohne Plugin fragt Filmarr Jellyfin regelmäßig. Mit Plugin meldet Jellyfin sich sofort.',
	'setup.jellyfin.plugin.1':
		'In Jellyfin unter Dashboard → Plugins → Katalog das Plugin „Webhook“ installieren und Jellyfin neu starten.',
	'setup.jellyfin.plugin.2': 'In den Einstellungen des Plugins „Add Generic Destination“ wählen.',
	'setup.jellyfin.plugin.3':
		'Als „Webhook Url“ die Webhook-Adresse von oben eintragen. Unter „Headers“ einen Eintrag mit dem Schlüssel Authorization und dem Wert der Kopfzeile von oben anlegen.',
	'setup.jellyfin.plugin.4':
		'Bei den Ereignissen „Item Added“, „Playback Start“ und „Playback Stop“ ankreuzen, bei den Arten „Movies“ und „Episodes“ (und „Series“, wenn neue Serien gemeldet werden sollen).',
	'setup.jellyfin.plugin.5': '„Send All Properties (ignores template)“ ankreuzen und speichern.',

	'setup.hermes.title': 'Hermes Zugang geben',
	'setup.hermes.text':
		'Hermes sucht und fragt über Filmarr an. Schalte die Werkzeuge ein, wähle das Seerr-Konto für seine Anfragen und erzeuge ein Token. Den fertigen Eintrag für die config.yaml von Hermes gibt es zum Kopieren.',
	'setup.skill.title': 'Skill in Hermes ablegen',
	'setup.skill.text':
		'Der Skill sagt Hermes, wann er Filmarr fragt und wann AudioARR, dass er vor jeder Anfrage nachfragt und wie er mit den Rückmeldungen umgeht.',
	'setup.skill.file': 'Skill {version}',
	'setup.skill.fileUnknown': 'Skill',
	'setup.skill.fileText': 'Die Fassung, die zu dieser Version von Filmarr gehört.',
	'setup.skill.download': 'SKILL.md herunterladen',
	'setup.skill.path': 'Ablage auf dem Rechner von Hermes',
	'setup.skill.steps': 'So geht’s',
	'setup.skill.step.1': 'SKILL.md herunterladen.',
	'setup.skill.step.2':
		'Auf dem Rechner von Hermes unter dem Pfad unten ablegen. Eine ältere Fassung dort ersetzen.',
	'setup.skill.step.3': 'In Matrix /reset an Hermes schicken. Danach kennt er den Skill.',
	'setup.skill.content': 'Inhalt ansehen',
	'setup.skill.contentLabel': 'SKILL.md',
	'setup.reports.title': 'Rückmeldungen an Hermes',
	'setup.reports.text':
		'Filmarr meldet Hermes von selbst, wenn ein Titel da ist oder etwas hängt. Dafür bekommt Hermes eine Route für Filmarr, und Filmarr die Adresse dieser Route.',

	'setup.done.title': 'Fertig',
	'setup.done.text':
		'Filmarr gleicht jetzt mit den verbundenen Diensten ab. Der erste Abgleich dauert ein paar Minuten, danach füllen sich Übersicht, Anfragen und Filme & Serien.',
	'setup.done.services': 'Dienste',
	'setup.done.notSet': 'Nicht eingerichtet',
	'setup.done.change': 'Ändern',
	'setup.done.hermes': 'Hermes',
	'setup.done.tools': 'Werkzeuge für den Agenten',
	'setup.done.token': 'Token',
	'setup.done.reports': 'Rückmeldungen',
	'setup.done.on': 'An',
	'setup.done.off': 'Aus',
	'setup.done.tokenSet': 'Erzeugt',
	'setup.done.tokenMissing': 'Fehlt',
	'setup.done.again':
		'Den Assistenten öffnest du jederzeit wieder unter Einstellungen → Verbindungen.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
