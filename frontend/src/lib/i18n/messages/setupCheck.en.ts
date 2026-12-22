import type de from './setupCheck.de.ts';

const messages: Record<keyof typeof de, string> = {
	'system.setup': 'Check the set-up',
	'system.setup.help':
		'One click asks every service once more and checks that everything fits together: connections, download clients with their categories, and folders. Nothing is changed.',
	'system.setup.intro':
		'Not checked yet. Worth doing after the set-up and after every change to Radarr, Sonarr or the download clients.',
	'system.setup.run': 'Check now',
	'system.setup.again': 'Check again',
	'system.setup.running': 'Checking …',
	'system.setup.runningHelp':
		'Filmarr asks every service and reads the queues. This takes up to a minute.',
	'system.setup.checkedAt': 'Checked {when}',
	'system.setup.allFine': 'Everything fits together.',
	'system.setup.summary': 'Errors: {errors}, warnings: {warnings}.',
	'system.setup.examples': 'For example: {names}',
	'system.setup.fix': 'Fix',
	'system.setup.area.connections': 'Connections',
	'system.setup.area.categories': 'Download clients and categories',
	'system.setup.area.paths': 'Folders',
	'system.setup.status.ok': 'OK',
	'system.setup.status.warning': 'Warning',
	'system.setup.status.error': 'Error',
	'system.setup.status.skipped': 'Not checked'
};

export default messages;
