/** The overview, the start page of Filmarr (FP-12). */
const messages = {
	'overview.title': 'Übersicht',
	'overview.empty.title': 'Noch kein Dienst verbunden',
	'overview.empty.text':
		'Hier steht später, was gerade läuft und was auf dich wartet. Dafür braucht Filmarr die Verbindungen zu deinen Diensten, zum Beispiel Radarr und Sonarr. Du trägst sie in den Einstellungen ein.',
	'overview.empty.action': 'Zu den Einstellungen',
	'overview.error': 'Die Übersicht ließ sich nicht laden.',

	'overview.numbers': 'Zahlen',
	'overview.number.waiting': 'Warten auf Freigabe',
	'overview.number.loading': 'Downloads',
	'overview.number.stuck': 'Hängen',
	'overview.number.there': 'In Jellyfin',

	'overview.sync.title': 'Der Abgleich klappt nicht überall',
	'overview.sync.failing': '{source}: {count} Fehlversuche in Folge',

	'overview.loading.title': 'Lädt gerade',
	'overview.loading.all': 'Alle Downloads',
	'overview.loading.none': 'Gerade lädt nichts.',
	'overview.loading.more': 'Weitere Downloads: {count}',
	'overview.waiting.title': 'Wartet auf Freigabe',
	'overview.waiting.all': 'Alle Anfragen',
	'overview.waiting.none': 'Keine Anfrage wartet auf dich.',
	'overview.stuck.title': 'Hängt',
	'overview.stuck.all': 'Alle mit Problem',
	'overview.stuck.none': 'Nichts hängt.',
	'overview.arrived.title': 'Zuletzt angekommen',
	'overview.arrived.all': 'Verlauf',
	'overview.arrived.none': 'In letzter Zeit ist nichts Neues in Jellyfin angekommen.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
