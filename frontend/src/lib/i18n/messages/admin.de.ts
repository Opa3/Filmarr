/** The frame of the admin area: side navigation, account and jump box. */
const messages = {
	'nav.label': 'Hauptnavigation',
	'nav.overview': 'Übersicht',
	'nav.system': 'System',
	'nav.settings': 'Einstellungen',
	'nav.group.media': 'Medien',
	'nav.group.operation': 'Betrieb',
	'nav.group.management': 'Verwaltung',
	'nav.readerOnly':
		'Diese Seite ist nur für Admins. Du bist als Leser angemeldet und siehst die Seiten links.',
	'nav.readerOnly.back': 'Zur Übersicht',

	'admin.account.label': 'Konto von {name}, {role}',
	'admin.account.role.admin': 'Admin',
	'admin.account.role.reader': 'Leser',

	'jump.label': 'Suchen oder springen',
	'jump.placeholder': 'Seite oder Einstellung',
	'jump.keys': 'Strg K',
	'jump.empty': 'Dazu gibt es keine Seite.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
