/** The page "Kalender" (FP-17): what comes out when, and whether it loads or is there. */
const messages = {
	'calendar.nav': 'Kalender',
	'calendar.title': 'Kalender',
	'calendar.note': 'Was Radarr und Sonarr erwarten, und ob es schon lädt oder da ist.',
	'calendar.view': 'Ansicht',
	'calendar.view.month': 'Monat',
	'calendar.view.list': 'Liste',
	'calendar.kind': 'Art',
	'calendar.kind.all': 'Alles',
	'calendar.kind.movie': 'Filme',
	'calendar.kind.series': 'Serien',
	'calendar.month': 'Monat',
	'calendar.previous': 'Voriger Monat',
	'calendar.next': 'Nächster Monat',
	'calendar.today': 'Heute',
	'calendar.state.upcoming': 'Erscheint',
	'calendar.state.cinema': 'Im Kino',
	'calendar.state.missing': 'Fehlt',
	'calendar.state.loading': 'Lädt',
	'calendar.state.there': 'Da',
	'calendar.release.cinema': 'Kinostart',
	'calendar.release.digital': 'Digital',
	'calendar.release.physical': 'Disc',
	'calendar.more': '+{count} weitere',
	'calendar.partly': '{there} von {count} da',
	'calendar.episodeName': '„{name}“',
	'calendar.jellyfin': 'In Jellyfin öffnen',
	'calendar.empty.title': 'Nichts in diesem Monat',
	'calendar.empty.text': 'Radarr und Sonarr erwarten im {month} nichts, was sie überwachen.',
	'calendar.noManagers.title': 'Weder Radarr noch Sonarr verbunden',
	'calendar.noManagers.text':
		'Der Kalender kommt von Radarr und Sonarr. Sobald einer der beiden verbunden ist, steht hier, was erscheint.',
	'calendar.noManagers.action': 'Verbindungen einrichten',
	'calendar.failed': '{service} hat nicht geantwortet: {error}',
	'calendar.error': 'Der Kalender ließ sich nicht laden.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
