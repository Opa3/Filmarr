import type de from './playback.de.ts';

const messages: Record<keyof typeof de, string> = {
	'playback.nav': 'Playbacks',
	'playback.title': 'Playbacks',
	'playback.count': 'Playbacks: {total}',
	'playback.error': 'The playbacks could not be loaded.',
	'playback.more': 'Load more ({shown} of {total})',

	'playback.search': 'Search',
	'playback.search.placeholder': 'Film, series, episode or person',
	'playback.person': 'Person',
	'playback.person.all': 'Everyone',
	'playback.kind': 'Kind',
	'playback.kind.all': 'All',
	'playback.kind.movie': 'Films',
	'playback.kind.episode': 'Episodes',
	'playback.span': 'Time',
	'playback.span.all': 'All time',
	'playback.span.1': 'Last 24 hours',
	'playback.span.7': 'Last 7 days',
	'playback.span.30': 'Last 30 days',
	'playback.span.90': 'Last 90 days',
	'playback.span.365': 'Last year',
	'playback.reset': 'Reset filters',
	'playback.none.title': 'No playbacks',
	'playback.none.text': 'No playback matches these filters.',
	'playback.empty.title': 'No playbacks yet',
	'playback.empty.text':
		'Filmarr writes them down once Jellyfin is connected. Its first run takes over what the accounts have watched already.',
	'playback.empty.settings': 'Settings',

	'playback.outdated.off':
		'“Write down playbacks” is off. What has been watched since is missing here.',
	'playback.outdated.stale':
		'What was watched in Jellyfin could last be read {time}. What ran since then may be missing here.',
	'playback.outdated.never':
		'Filmarr has not read yet what was watched in Jellyfin. Things that were watched may show as never watched here.',
	'playback.outdated.settings': 'Playback settings',

	'playback.state.running': 'Playing',
	'playback.state.paused': 'Paused',
	'playback.state.completed': 'Watched to the end',
	'playback.state.stopped': 'Stopped',
	'playback.state.started': 'Started',
	'playback.state.ended': 'Ended',
	'playback.at': 'at {percent}',
	'playback.watched': '{time} watched',
	'playback.lastState': 'Time from what Jellyfin keeps about the account',
	'playback.method.DirectPlay': 'Direct',
	'playback.method.Remux': 'Remuxed',
	'playback.method.DirectStream': 'Audio converted',
	'playback.method.Transcode': 'Transcoded',
	'playback.unmatched': 'Not matched',

	'playback.now.title': 'Playing now',
	'playback.now.all': 'All playbacks',
	'playback.now.position': '{position} of {runtime}',

	'playback.people.title': 'People',
	'playback.people.recent': '{count} in 30 days',
	'playback.people.last': 'Last {when}',
	'playback.people.never': 'Nothing watched yet',
	'playback.people.watching': 'Watching now',
	'playback.people.gone': 'No longer in Jellyfin',
	'playback.people.disabled': 'Disabled',
	'playback.people.admin': 'Admin',
	'playback.people.show': 'Playbacks of {name}',

	'playback.watchers.title': 'Watched by',
	'playback.watchers.none': 'Nobody yet.',
	'playback.watchers.completed': 'Watched to the end',
	'playback.watchers.started': 'Started',
	'playback.watchers.episodes': 'Episodes watched: {count}',
	'playback.watchers.lastEpisode': 'Last {episode}',
	'playback.watchers.plays': 'Playbacks: {count}',
	'playback.watchers.watching': 'Watching now',
	'playback.watchers.all': 'All playbacks',

	'playback.settings.tab': 'Playbacks',
	'playback.settings.title': 'Playbacks',
	'playback.settings.text':
		'Who watches what in Jellyfin, and when. Only admins see it; notifications and Hermes get none of it.',
	'playback.settings.enabled': 'Write down playbacks',
	'playback.settings.enabled.hint':
		'Off: Filmarr no longer asks Jellyfin and writes nothing down. What is there stays.',
	'playback.settings.keepDays': 'Keep (days)',
	'playback.settings.keepDays.hint':
		'Older playbacks are deleted once a day. 0 keeps everything. What Jellyfin itself knows about the accounts stays.',

	'job.playback.watch': 'Playbacks: watch Jellyfin',
	'job.playback.hook': 'Record a playback from the webhook',
	'job.playback.purge': 'Delete old playbacks'
};

export default messages;
