import type de from './overview.de.ts';

const messages: Record<keyof typeof de, string> = {
	'overview.title': 'Overview',
	'overview.empty.title': 'No service connected yet',
	'overview.empty.text':
		'Later this page shows what is running and what is waiting for you. For that Filmarr needs the connections to your services, for example Radarr and Sonarr. You enter them in the settings.',
	'overview.empty.action': 'Go to the settings',
	'overview.error': 'The overview could not be loaded.',

	'overview.numbers': 'Numbers',
	'overview.number.waiting': 'Awaiting approval',
	'overview.number.loading': 'Downloads',
	'overview.number.stuck': 'Stuck',
	'overview.number.there': 'In Jellyfin',

	'overview.sync.title': 'The sync does not work everywhere',
	'overview.sync.failing': '{source}: {count} failures in a row',

	'overview.loading.title': 'Loading now',
	'overview.loading.all': 'All downloads',
	'overview.loading.none': 'Nothing is loading right now.',
	'overview.loading.more': 'More downloads: {count}',
	'overview.waiting.title': 'Awaiting approval',
	'overview.waiting.all': 'All requests',
	'overview.waiting.none': 'No request is waiting for you.',
	'overview.stuck.title': 'Stuck',
	'overview.stuck.all': 'All with a problem',
	'overview.stuck.none': 'Nothing is stuck.',
	'overview.arrived.title': 'Arrived last',
	'overview.arrived.all': 'History',
	'overview.arrived.none': 'Nothing new has arrived in Jellyfin lately.'
};

export default messages;
