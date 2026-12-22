/** Die Gesamtübersicht: was hängt, was lädt und was neu ist, in Filmarr und AudioARR zusammen. */
const messages = {
	'dashboard.nav': 'Gesamtübersicht',
	'dashboard.title': 'Gesamtübersicht',
	'dashboard.note': 'Was hängt, was lädt und was neu ist: Filmarr und AudioARR in einer Ansicht.',
	'dashboard.error': 'Die Gesamtübersicht ließ sich nicht laden.',

	'dashboard.stuck.title': 'Hängt',
	'dashboard.stuck.text': 'Wartet auf eine Entscheidung oder einen Eingriff, das Älteste zuerst.',
	'dashboard.stuck.none': 'Nichts hängt.',
	'dashboard.loading.title': 'Lädt',
	'dashboard.loading.text': 'Wird geladen, importiert oder umgewandelt, das Weiteste zuerst.',
	'dashboard.loading.none': 'Gerade lädt nichts.',
	'dashboard.recent.title': 'Neu',
	'dashboard.recent.text': 'Neu dazugekommen, das Neueste zuerst. Zeitraum: {span}.',
	'dashboard.recent.none': 'In diesem Zeitraum ist nichts dazugekommen.',
	'dashboard.more': 'Und {count} weitere in der App selbst.',
	'dashboard.opensIn': 'Öffnet {app}',

	'dashboard.media.book': 'Buch',
	'dashboard.media.movie': 'Film',
	'dashboard.media.series': 'Serie',

	'dashboard.off.title': 'Die Gesamtübersicht ist aus',
	'dashboard.off.text':
		'Sie zeigt Filmarr und AudioARR in einer Ansicht. Einschalten kannst du sie in den Einstellungen unter Verbindungen.',
	'dashboard.off.open': 'Zu den Einstellungen',

	'dashboard.other.title': '{app} fehlt in dieser Ansicht',
	'dashboard.other.not_set_up':
		'Die Verbindung zu AudioARR ist noch nicht eingerichtet. Bis dahin zeigt die Seite nur Filmarr.',
	'dashboard.other.unreachable':
		'AudioARR antwortet nicht. Die Seite zeigt vorerst nur Filmarr und versucht es in einer Minute wieder.',
	'dashboard.other.refused':
		'AudioARR nimmt den API-Key nicht an. Die Seite zeigt vorerst nur Filmarr.',
	'dashboard.other.outdated':
		'Diese Version von AudioARR kennt die Gesamtübersicht noch nicht. Mit einer neueren Version erscheint AudioARR hier.',
	'dashboard.other.invalid':
		'AudioARR hat etwas geantwortet, das Filmarr nicht versteht. Ist die Adresse die von AudioARR?',
	'dashboard.other.connect': 'Verbindung einrichten',
	'dashboard.other.check': 'Verbindung testen',

	'dashboard.settings.title': 'Gesamtübersicht',
	'dashboard.settings.text':
		'Eine Seite für Filmarr und AudioARR zusammen: was hängt, was lädt und was neu ist. Sie liest AudioARR über die Verbindung oben. In AudioARR gibt es denselben Schalter.',
	'dashboard.settings.enabled': 'Gesamtübersicht anzeigen',
	'dashboard.settings.enabled.hint':
		'Aus: die Seite fehlt in der Navigation. AudioARR kann Filmarrs Teil trotzdem lesen.',
	'dashboard.settings.newDays': 'Neu: Tage',
	'dashboard.settings.newDays.hint': 'So weit zurück reicht die Spalte „Neu“. 1 bis 60 Tage.',

	'dashboard.kind.approval': 'Freigabe nötig',
	'dashboard.kind.import_blocked': 'Import hängt',
	'dashboard.kind.download_failed': 'Download fehlgeschlagen',
	'dashboard.kind.stalled': 'Download steht',
	'dashboard.kind.not_found': 'Nichts gefunden',
	'dashboard.kind.request_failed': 'Anfrage klemmt',
	'dashboard.kind.not_in_jellyfin': 'Fehlt in Jellyfin',
	'dashboard.kind.subtitles_missing': 'Untertitel fehlen',
	'dashboard.kind.service': 'Dienst',
	'dashboard.kind.attention': 'Eingriff nötig',
	'dashboard.kind.failed': 'Fehlgeschlagen',
	'dashboard.kind.report': 'Gemeldet',
	'dashboard.kind.pending': 'Wartet',
	'dashboard.kind.searching': 'Sucht',
	'dashboard.kind.downloading': 'Lädt',
	'dashboard.kind.importing': 'Wird importiert',
	'dashboard.kind.converting': 'Wird umgewandelt'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
