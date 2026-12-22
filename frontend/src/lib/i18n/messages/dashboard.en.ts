import type de from './dashboard.de.ts';

/** The combined overview. See dashboard.de.ts. */
const messages: Record<keyof typeof de, string> = {
	'dashboard.nav': 'Combined overview',
	'dashboard.title': 'Combined overview',
	'dashboard.note':
		'What is stuck, what is loading and what is new: Filmarr and AudioARR in one view.',
	'dashboard.error': 'The combined overview could not be loaded.',

	'dashboard.stuck.title': 'Stuck',
	'dashboard.stuck.text': 'Waits for a decision or for you to step in, the oldest first.',
	'dashboard.stuck.none': 'Nothing is stuck.',
	'dashboard.loading.title': 'Loading',
	'dashboard.loading.text': 'Being loaded, imported or converted, the furthest along first.',
	'dashboard.loading.none': 'Nothing is loading right now.',
	'dashboard.recent.title': 'New',
	'dashboard.recent.text': 'Newly arrived, the newest first. Period: {span}.',
	'dashboard.recent.none': 'Nothing arrived in this period.',
	'dashboard.more': 'And {count} more in the app itself.',
	'dashboard.opensIn': 'Opens {app}',

	'dashboard.media.book': 'Book',
	'dashboard.media.movie': 'Film',
	'dashboard.media.series': 'Series',

	'dashboard.off.title': 'The combined overview is off',
	'dashboard.off.text':
		'It shows Filmarr and AudioARR in one view. You can switch it on in the settings under Connections.',
	'dashboard.off.open': 'Go to the settings',

	'dashboard.other.title': '{app} is missing from this view',
	'dashboard.other.not_set_up':
		'The connection to AudioARR is not set up yet. Until then the page shows Filmarr only.',
	'dashboard.other.unreachable':
		'AudioARR does not answer. For now the page shows Filmarr only and tries again in a minute.',
	'dashboard.other.refused':
		'AudioARR does not accept the API key. For now the page shows Filmarr only.',
	'dashboard.other.outdated':
		'This version of AudioARR does not know the combined overview yet. With a newer version AudioARR shows up here.',
	'dashboard.other.invalid':
		'AudioARR answered with something Filmarr does not understand. Is the address the one of AudioARR?',
	'dashboard.other.connect': 'Set up the connection',
	'dashboard.other.check': 'Test the connection',

	'dashboard.settings.title': 'Combined overview',
	'dashboard.settings.text':
		'One page for Filmarr and AudioARR together: what is stuck, what is loading and what is new. It reads AudioARR through the connection above. AudioARR has the same switch.',
	'dashboard.settings.enabled': 'Show the combined overview',
	'dashboard.settings.enabled.hint':
		"Off: the page is missing from the navigation. AudioARR can still read Filmarr's part.",
	'dashboard.settings.newDays': 'New: days',
	'dashboard.settings.newDays.hint': 'How far back the column "New" reaches. 1 to 60 days.',

	'dashboard.kind.approval': 'Needs approval',
	'dashboard.kind.import_blocked': 'Import stuck',
	'dashboard.kind.download_failed': 'Download failed',
	'dashboard.kind.stalled': 'Download stalled',
	'dashboard.kind.not_found': 'Nothing found',
	'dashboard.kind.request_failed': 'Request failed',
	'dashboard.kind.not_in_jellyfin': 'Not in Jellyfin',
	'dashboard.kind.subtitles_missing': 'Subtitles missing',
	'dashboard.kind.service': 'Service',
	'dashboard.kind.attention': 'Needs attention',
	'dashboard.kind.failed': 'Failed',
	'dashboard.kind.report': 'Reported',
	'dashboard.kind.pending': 'Waiting',
	'dashboard.kind.searching': 'Searching',
	'dashboard.kind.downloading': 'Loading',
	'dashboard.kind.importing': 'Importing',
	'dashboard.kind.converting': 'Converting'
};

export default messages;
