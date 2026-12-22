import type de from './calendar.de.ts';

const messages: Record<keyof typeof de, string> = {
	'calendar.nav': 'Calendar',
	'calendar.title': 'Calendar',
	'calendar.note': 'What Radarr and Sonarr expect, and whether it is loading or there already.',
	'calendar.view': 'View',
	'calendar.view.month': 'Month',
	'calendar.view.list': 'List',
	'calendar.kind': 'Kind',
	'calendar.kind.all': 'All',
	'calendar.kind.movie': 'Films',
	'calendar.kind.series': 'Series',
	'calendar.month': 'Month',
	'calendar.previous': 'Previous month',
	'calendar.next': 'Next month',
	'calendar.today': 'Today',
	'calendar.state.upcoming': 'Coming',
	'calendar.state.cinema': 'In cinemas',
	'calendar.state.missing': 'Missing',
	'calendar.state.loading': 'Loading',
	'calendar.state.there': 'There',
	'calendar.release.cinema': 'Cinema release',
	'calendar.release.digital': 'Digital',
	'calendar.release.physical': 'Disc',
	'calendar.more': '+{count} more',
	'calendar.partly': '{there} of {count} there',
	'calendar.episodeName': '“{name}”',
	'calendar.jellyfin': 'Open in Jellyfin',
	'calendar.empty.title': 'Nothing this month',
	'calendar.empty.text': 'Radarr and Sonarr expect nothing they monitor in {month}.',
	'calendar.noManagers.title': 'Neither Radarr nor Sonarr is connected',
	'calendar.noManagers.text':
		'The calendar comes from Radarr and Sonarr. Once one of them is connected, this page shows what comes out.',
	'calendar.noManagers.action': 'Set up connections',
	'calendar.failed': '{service} did not answer: {error}',
	'calendar.error': 'The calendar could not be loaded.'
};

export default messages;
