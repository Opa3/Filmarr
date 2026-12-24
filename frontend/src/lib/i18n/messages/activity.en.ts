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
	'activity.blocklist.title': 'Blocklist',
	'activity.blocklist.text': 'Radarr and Sonarr do not load these releases again.',
	'activity.blocklist.empty': 'Nothing is blocked.',
	'activity.blocklist.error': 'The blocklist could not be loaded.',
	'activity.blocklist.away':
		'{service} does not answer right now, its blocked releases are missing here.',
	'activity.blocklist.search': 'Search a release or title',
	'activity.blocklist.noMatch': 'Nothing blocked matches that.',
	'activity.blocklist.byHand': 'Blocked through Filmarr or {service}',
	'activity.blocklist.unnamed': 'Release without a name',
	'activity.blocklist.lift': 'Unblock',
	'activity.blocklist.liftOne': 'Unblock “{release}”',
	'activity.blocklist.lift.hint':
		'{service} may load the release again when it comes across it. Nothing is searched.',
	'activity.blocklist.lifted': 'Unblocked: {release}. {service} may load it again.',
	'activity.blocklist.failed': 'That did not go through, {service} refused or did not answer.',
	'activity.blocklist.more': 'Show more ({shown} of {total})',
	'activity.blocklist.cut': 'Only the newest 1000 entries of {service} are listed here.',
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
