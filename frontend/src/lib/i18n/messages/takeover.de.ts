/** Einstellungen von AudioARR übernehmen (docs/einstellungen-teilen.md). */
const messages = {
	'takeover.title': 'Einstellungen von AudioARR übernehmen',
	'takeover.description':
		'Was beide Apps brauchen, trägst du nur einmal ein: KI-Zugang, Benachrichtigungswege und Download-Dienste. Schlüssel und Passwörter siehst du hier nicht, sie werden nur übertragen. Schalter, Limits, Kategorien und Ordner bleiben, wie sie sind.',
	'takeover.failed': 'Die Einstellungen von AudioARR ließen sich nicht abfragen.',
	'takeover.again': 'Nochmal fragen',

	'takeover.group.ai': 'KI',
	'takeover.group.ai.text':
		'Anbieter, Schlüssel, Modelle und Ersatz-Anbieter. Die Limits bleiben pro App.',
	'takeover.group.channels': 'Benachrichtigungen',
	'takeover.group.channels.text':
		'Adressen und Zugänge von ntfy, Matrix, E-Mail und Webhook. Ob ein Weg an ist und was er meldet, bleibt hier.',
	'takeover.group.downloads': 'Download-Dienste',
	'takeover.group.downloads.text':
		'Adresse und Zugang von Prowlarr, SABnzbd und qBittorrent als Verbindungen. Kategorien bleiben hier.',

	'takeover.section.ai': 'KI',
	'takeover.section.email': 'E-Mail',
	'takeover.section.ntfy': 'ntfy',
	'takeover.section.matrix': 'Matrix',
	'takeover.section.webhook': 'Webhook',
	'takeover.section.prowlarr': 'Prowlarr',
	'takeover.section.sabnzbd': 'SABnzbd',
	'takeover.section.qbittorrent': 'qBittorrent',

	'takeover.status.new': 'neu',
	'takeover.status.same': 'gleich',
	'takeover.status.different': 'anders',
	'takeover.here': 'hier',

	'takeover.nothing': 'In AudioARR ist dafür nichts eingetragen.',
	'takeover.summary': '{fresh} neu, {different} anders',
	'takeover.overwrite': 'Auch die {count} anderen Werte überschreiben, die hier schon stehen',
	'takeover.apply': 'Übernehmen',
	'takeover.working': 'Übernehme …',
	'takeover.done': '{count} Felder übernommen.',
	'takeover.error': '{section} wurde nicht übernommen: {reason}',

	'takeover.state.not_set_up':
		'Die Verbindung zu AudioARR ist noch nicht eingerichtet. Trag oben Adresse und API-Key ein.',
	'takeover.state.unreachable': 'AudioARR antwortet nicht. Läuft es, stimmt die Adresse?',
	'takeover.state.refused': 'AudioARR nimmt den API-Key nicht an.',
	'takeover.state.outdated':
		'Diese Version von AudioARR kann das noch nicht. Mit einer neueren Version geht es.',
	'takeover.state.invalid':
		'AudioARR hat etwas geantwortet, das Filmarr nicht versteht. Ist die Adresse die von AudioARR?',
	'takeover.state.off':
		'AudioARR gibt seine Einstellungen nicht heraus. In AudioARR unter Einstellungen → Verbindungen im Kasten „Filmarr“ „Einstellungen an Filmarr weitergeben“ einschalten.',

	'connections.audioarr.share': 'Einstellungen an AudioARR weitergeben',
	'connections.audioarr.share.hint':
		'Erlaubt AudioARR, KI-Zugang, Benachrichtigungswege und Download-Dienste von hier zu holen, damit du sie nur einmal einträgst. Die Werte verlassen Filmarr im Klartext, aber nur an AudioARR mit seinem API-Key. Aus: nichts wird herausgegeben.',

	'connections.audioarr.audiobooks': 'Gehörte Hörbücher in die Vorschläge einbeziehen',
	'connections.audioarr.audiobooks.hint':
		'Die Vorschläge für Filme und Serien (Seite „Vorschläge“) berücksichtigen auch, welche Hörbücher die Person in AudioARR gehört hat. Dafür muss die Person hier unter Personen ihren Login haben. Die Titel gehen an die KI, ohne Namen. Aus: nur der Verlauf aus Jellyfin zählt.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
