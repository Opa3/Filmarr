/** „Nicht mehr angeschaut“: was lange keiner geschaut hat und wie viel Platz es belegt (FP-25). */
const messages = {
	'playback.tabs.label': 'Ansichten der Wiedergaben',
	'playback.tabs.history': 'Verlauf',
	'playback.tabs.unwatched': 'Nicht mehr angeschaut',

	'unwatched.note': 'Treffer: {total} · zusammen {size}',
	'unwatched.hint': 'Nur eine Liste für die Bereinigung: hier wird nichts gelöscht.',
	'unwatched.error': 'Die Liste ließ sich nicht laden.',
	'unwatched.more': 'Weitere laden ({shown} von {total})',

	'unwatched.idle': 'Nicht angeschaut seit',
	'unwatched.added': 'Hinzugefügt vor mehr als',
	'unwatched.span.count': 'Anzahl',
	'unwatched.span.any': 'egal',
	'unwatched.unit': 'Einheit',
	'unwatched.unit.d': 'Tagen',
	'unwatched.unit.w': 'Wochen',
	'unwatched.unit.m': 'Monaten',
	'unwatched.never': 'Nie angeschaut',
	'unwatched.person': 'Person',
	'unwatched.person.all': 'Alle',
	'unwatched.person.hint':
		'Mit einer Person zählt nur, was sie geschaut hat; mit „Alle“ zählt jede Wiedergabe.',
	'unwatched.kind': 'Art',
	'unwatched.kind.all': 'Alle',
	'unwatched.kind.movie': 'Filme',
	'unwatched.kind.series': 'Serien',
	'unwatched.size': 'Mindestens (GB)',
	'unwatched.requested': 'Gewünscht von',
	'unwatched.requested.any': 'Egal',
	'unwatched.seasons': 'Staffeln einzeln',
	'unwatched.sort': 'Sortieren nach',
	'unwatched.sort.size': 'Größe',
	'unwatched.sort.watched': 'Zuletzt angeschaut',
	'unwatched.sort.added': 'Hinzugefügt',
	'unwatched.reset': 'Filter zurücksetzen',

	'unwatched.season': 'Staffel {number}',
	'unwatched.episodes': 'Folgen: {count}',
	'unwatched.sizeUnknown': 'Größe unbekannt',
	'unwatched.onlyJellyfin': 'Nur in Jellyfin',
	'unwatched.lastWatched': 'Zuletzt angeschaut {when}',
	'unwatched.lastWatchedBy': 'Zuletzt angeschaut {when} von {name}',
	'unwatched.watchedUnknown': 'Angeschaut, Zeitpunkt unbekannt',
	'unwatched.watchedUnknownBy': 'Von {name} angeschaut, Zeitpunkt unbekannt',
	'unwatched.neverWatched': 'Nie angeschaut',
	'unwatched.notInJellyfin': 'Nicht in Jellyfin gefunden, ob angeschaut ist unbekannt',
	'unwatched.addedAt': 'Hinzugefügt {when}',
	'unwatched.requestedBy': 'Gewünscht von {names}',

	'unwatched.none.title': 'Nichts gefunden',
	'unwatched.none.text': 'Zu diesen Filtern passt kein Film und keine Serie.',
	'unwatched.empty.title': 'Noch nichts auf der Platte',
	'unwatched.empty.text':
		'Sobald Radarr und Sonarr abgeglichen sind, steht hier, was wie viel Platz belegt und wann es zuletzt geschaut wurde.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
