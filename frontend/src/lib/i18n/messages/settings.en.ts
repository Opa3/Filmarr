import type de from './settings.de.ts';

const messages: Record<keyof typeof de, string> = {
	'settings.title': 'Settings',
	'settings.tab.label': 'Settings areas',
	'settings.tab.general': 'General',
	'settings.tab.security': 'Sign-in',

	'settings.save': 'Save',
	'settings.saving': 'Saving …',
	'settings.saved': 'Saved.',
	'settings.discard': 'Discard',
	'settings.unsaved': 'Unsaved changes',
	'settings.invalid': 'Please check the marked fields.',
	'settings.error.url': 'Must start with http:// or https://.',
	'settings.error.secretAgain':
		'The address now leads to another server. Please enter this again, the stored value only goes to the server before.',
	'settings.error.required': 'Please fill in.',
	'settings.error.min': 'At least {min}.',
	'settings.error.max': 'At most {max}.',
	'settings.more': 'More settings',
	'settings.noLimit': 'No limit',

	'settings.test': 'Test connection',
	'settings.testing': 'Testing …',
	'settings.test.hint': 'The test uses the values in the form, saved or not.',
	'settings.test.ok': 'Connected',
	'settings.test.failed': 'Connection failed',
	'settings.test.version': 'Version {version}',

	'settings.secret.set': 'stored',
	'settings.secret.notSet': 'not stored',
	'settings.secret.keep': 'Leave empty to keep the stored value',
	'settings.secret.remove': 'Remove',
	'settings.secret.keepStored': 'Keep it',
	'settings.secret.willRemove': 'Will be removed when saving.',

	'settings.display.title': 'Display',
	'settings.display.text': 'Language, theme and colours apply to this browser.',

	'settings.general.title': 'Address',
	'settings.general.text':
		'The address of Filmarr in the browser. Filmarr uses it wherever it hands out a link to itself, for example for the way back from Keycloak.',
	'settings.general.publicUrl': 'Address of Filmarr',
	'settings.general.publicUrl.hint':
		'For example https://filmarr.example.org. Empty: Filmarr takes the address of the request at hand.'
};

export default messages;
