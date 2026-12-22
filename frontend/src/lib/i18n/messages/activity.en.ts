import type de from './activity.de.ts';

const messages: Record<keyof typeof de, string> = {
	'activity.nav': 'Activity',
	'activity.title': 'Activity',
	'activity.queue.title': 'Running now',
	'activity.queue.text': 'Downloads in SABnzbd and qBittorrent, as Radarr and Sonarr see them.',
	'activity.queue.summary': 'Downloads: {count}',
	'activity.queue.summarySpeed': 'Downloads: {count} · together {speed}/s',
	'activity.queue.empty': 'Nothing is loading right now.',
	'activity.queue.error': 'The downloads could not be loaded.',
	'activity.queue.noTitle': 'No title in Radarr or Sonarr',
	'activity.queue.unmatched':
		'Downloads in SABnzbd or qBittorrent that belong to no title: {count}',
	'activity.history.title': 'History',
	'activity.history.text': 'What happened to films and series, newest first.',
	'activity.history.show': 'Show',
	'activity.history.all': 'Everything',
	'activity.history.requests': 'Requests',
	'activity.history.downloads': 'Downloads',
	'activity.history.arrivals': 'Arrived',
	'activity.history.library': 'Library',
	'activity.history.empty': 'Nothing has happened here yet.',
	'activity.history.error': 'The history could not be loaded.',
	'activity.history.more': 'Show older'
};

export default messages;
