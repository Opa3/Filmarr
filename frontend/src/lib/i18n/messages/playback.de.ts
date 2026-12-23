/** Wiedergaben: wer wann was schaut, was lange nicht mehr angeschaut wurde (FP-25). */
const messages = {
	'playback.nav': 'Wiedergaben',
	'playback.title': 'Wiedergaben',
	'playback.count': 'Wiedergaben: {total}',
	'playback.error': 'Die Wiedergaben ließen sich nicht laden.',
	'playback.more': 'Weitere laden ({shown} von {total})',

	'playback.search': 'Suche',
	'playback.search.placeholder': 'Film, Serie, Folge oder Person',
	'playback.person': 'Person',
	'playback.person.all': 'Alle',
	'playback.kind': 'Art',
	'playback.kind.all': 'Alle',
	'playback.kind.movie': 'Filme',
	'playback.kind.episode': 'Folgen',
	'playback.span': 'Zeitraum',
	'playback.span.all': 'Gesamt',
	'playback.span.1': 'Letzte 24 Stunden',
	'playback.span.7': 'Letzte 7 Tage',
	'playback.span.30': 'Letzte 30 Tage',
	'playback.span.90': 'Letzte 90 Tage',
	'playback.span.365': 'Letztes Jahr',
	'playback.reset': 'Filter zurücksetzen',
	'playback.none.title': 'Keine Wiedergaben',
	'playback.none.text': 'Zu diesen Filtern gibt es keine Wiedergabe.',
	'playback.empty.title': 'Noch keine Wiedergaben',
	'playback.empty.text':
		'Filmarr schreibt mit, sobald Jellyfin verbunden ist. Beim ersten Lauf übernimmt es, was die Konten schon gesehen haben.',
	'playback.empty.settings': 'Einstellungen',

	'playback.outdated.off':
		'„Wiedergaben mitschreiben“ ist aus. Was inzwischen angeschaut wurde, fehlt hier.',
	'playback.outdated.stale':
		'Was in Jellyfin angeschaut wurde, ließ sich zuletzt {time} lesen. Was seitdem lief, kann hier fehlen.',
	'playback.outdated.never':
		'Was in Jellyfin angeschaut wurde, hat Filmarr noch nicht gelesen. Geschautes kann hier als nie angeschaut stehen.',
	'playback.outdated.settings': 'Einstellungen für Wiedergaben',

	'playback.state.running': 'Läuft',
	'playback.state.paused': 'Pausiert',
	'playback.state.completed': 'Zu Ende geschaut',
	'playback.state.stopped': 'Abgebrochen',
	'playback.state.started': 'Angefangen',
	'playback.state.ended': 'Beendet',
	'playback.at': 'bei {percent}',
	'playback.watched': '{time} geschaut',
	'playback.lastState': 'Zeitpunkt aus dem letzten Stand von Jellyfin',
	'playback.method.DirectPlay': 'Direkt',
	'playback.method.Remux': 'Umgepackt',
	'playback.method.DirectStream': 'Ton umgewandelt',
	'playback.method.Transcode': 'Umgewandelt',
	'playback.unmatched': 'Nicht zugeordnet',

	'playback.now.title': 'Läuft gerade',
	'playback.now.all': 'Alle Wiedergaben',
	'playback.now.position': '{position} von {runtime}',

	'playback.people.title': 'Personen',
	'playback.people.recent': '{count} in 30 Tagen',
	'playback.people.last': 'Zuletzt {when}',
	'playback.people.never': 'Noch nichts geschaut',
	'playback.people.watching': 'Schaut gerade',
	'playback.people.gone': 'Nicht mehr in Jellyfin',
	'playback.people.disabled': 'Gesperrt',
	'playback.people.admin': 'Admin',
	'playback.people.show': 'Wiedergaben von {name}',

	'playback.watchers.title': 'Gesehen von',
	'playback.watchers.none': 'Noch niemand.',
	'playback.watchers.completed': 'Zu Ende geschaut',
	'playback.watchers.started': 'Angefangen',
	'playback.watchers.episodes': 'Folgen gesehen: {count}',
	'playback.watchers.lastEpisode': 'Zuletzt {episode}',
	'playback.watchers.plays': 'Wiedergaben: {count}',
	'playback.watchers.watching': 'Schaut gerade',
	'playback.watchers.all': 'Alle Wiedergaben',

	'playback.settings.tab': 'Wiedergaben',
	'playback.settings.title': 'Wiedergaben',
	'playback.settings.text':
		'Wer wann was in Jellyfin schaut. Nur Admins sehen es; Benachrichtigungen und Hermes bekommen nichts davon.',
	'playback.settings.enabled': 'Wiedergaben mitschreiben',
	'playback.settings.enabled.hint':
		'Aus: Filmarr fragt Jellyfin nicht mehr und schreibt nichts mehr mit. Was schon da ist, bleibt.',
	'playback.settings.keepDays': 'Behalten (Tage)',
	'playback.settings.keepDays.hint':
		'Ältere Wiedergaben werden einmal am Tag gelöscht. 0 behält alles. Was Jellyfin selbst über die Konten weiß, bleibt.',

	'job.playback.watch': 'Wiedergaben: Jellyfin beobachten',
	'job.playback.hook': 'Wiedergabe aus dem Webhook mitschreiben',
	'job.playback.purge': 'Alte Wiedergaben löschen'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
