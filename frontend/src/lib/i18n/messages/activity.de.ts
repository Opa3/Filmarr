/** The page "Aktivität": the shared queue and the history of films and series (FP-12). */
const messages = {
	'activity.nav': 'Aktivität',
	'activity.title': 'Aktivität',
	'activity.queue.title': 'Läuft gerade',
	'activity.queue.text': 'Downloads in SABnzbd und qBittorrent, wie Radarr und Sonarr sie sehen.',
	'activity.queue.summary': 'Downloads: {count}',
	'activity.queue.summarySpeed': 'Downloads: {count} · zusammen {speed}/s',
	'activity.queue.empty': 'Gerade lädt nichts.',
	'activity.queue.error': 'Die Downloads ließen sich nicht laden.',
	'activity.queue.noTitle': 'Ohne Titel in Radarr oder Sonarr',
	'activity.queue.unmatched':
		'Downloads in SABnzbd oder qBittorrent, die zu keinem Titel gehören: {count}',
	'activity.blocklist.title': 'Sperrliste',
	'activity.blocklist.text': 'Diese Releases laden Radarr und Sonarr nicht noch einmal.',
	'activity.blocklist.empty': 'Nichts ist gesperrt.',
	'activity.blocklist.error': 'Die Sperrliste ließ sich nicht laden.',
	'activity.blocklist.away':
		'{service} antwortet gerade nicht, seine gesperrten Releases fehlen hier.',
	'activity.blocklist.search': 'Release oder Titel suchen',
	'activity.blocklist.noMatch': 'Dazu ist nichts gesperrt.',
	'activity.blocklist.byHand': 'Gesperrt über Filmarr oder {service}',
	'activity.blocklist.unnamed': 'Release ohne Namen',
	'activity.blocklist.lift': 'Freigeben',
	'activity.blocklist.liftOne': '„{release}“ freigeben',
	'activity.blocklist.lift.hint':
		'{service} darf das Release wieder laden, wenn es ihm begegnet. Gesucht wird nicht.',
	'activity.blocklist.lifted': 'Freigegeben: {release}. {service} darf es wieder laden.',
	'activity.blocklist.failed':
		'Das ging nicht durch, {service} hat abgelehnt oder nicht geantwortet.',
	'activity.blocklist.more': 'Mehr zeigen ({shown} von {total})',
	'activity.blocklist.cut': 'Von {service} stehen hier nur die neuesten 1000 Einträge.',
	'activity.history.title': 'Verlauf',
	'activity.history.text': 'Was mit Filmen und Serien passiert ist, das Neueste zuerst.',
	'activity.history.show': 'Zeigen',
	'activity.history.all': 'Alles',
	'activity.history.requests': 'Anfragen',
	'activity.history.downloads': 'Downloads',
	'activity.history.arrivals': 'Angekommen',
	'activity.history.library': 'Bibliothek',
	'activity.history.empty': 'Hier ist noch nichts passiert.',
	'activity.history.error': 'Der Verlauf ließ sich nicht laden.',
	'activity.history.more': 'Ältere zeigen'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
