import type de from './admin.de.ts';

const messages: Record<keyof typeof de, string> = {
	'nav.label': 'Main navigation',
	'nav.overview': 'Overview',
	'nav.system': 'System',
	'nav.settings': 'Settings',
	'nav.group.media': 'Media',
	'nav.group.operation': 'Operation',
	'nav.group.management': 'Management',
	'nav.readerOnly':
		'This page is for admins only. You are signed in as a reader and see the pages on the left.',
	'nav.readerOnly.back': 'To the overview',

	'admin.account.label': 'Account of {name}, {role}',
	'admin.account.role.admin': 'Admin',
	'admin.account.role.reader': 'Reader',

	'jump.label': 'Search or jump',
	'jump.placeholder': 'Page or setting',
	'jump.keys': 'Ctrl K',
	'jump.empty': 'There is no page for that.'
};

export default messages;
