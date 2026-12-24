/** The settings: their frame, the kit every settings page is built from, and "Allgemein". */
const messages = {
	'settings.title': 'Einstellungen',
	'settings.tab.label': 'Bereiche der Einstellungen',
	'settings.tab.general': 'Allgemein',
	'settings.tab.security': 'Anmeldung',

	'settings.save': 'Speichern',
	'settings.saving': 'Wird gespeichert …',
	'settings.saved': 'Gespeichert.',
	'settings.discard': 'Verwerfen',
	'settings.unsaved': 'Ungespeicherte Änderungen',
	'settings.invalid': 'Bitte die markierten Felder prüfen.',
	'settings.error.url': 'Muss mit http:// oder https:// beginnen.',
	'settings.error.secretAgain':
		'Die Adresse führt jetzt zu einem anderen Server. Bitte hier neu eingeben, der gespeicherte Wert geht nur an den bisherigen.',
	'settings.error.required': 'Bitte ausfüllen.',
	'settings.error.min': 'Mindestens {min}.',
	'settings.error.max': 'Höchstens {max}.',
	'settings.more': 'Weitere Einstellungen',
	'settings.noLimit': 'Keine Grenze',

	'settings.test': 'Verbindung testen',
	'settings.testing': 'Wird getestet …',
	'settings.test.hint': 'Getestet werden die Werte im Formular, auch ungespeicherte.',
	'settings.test.ok': 'Verbindung steht',
	'settings.test.failed': 'Verbindung fehlgeschlagen',
	'settings.test.version': 'Version {version}',

	'settings.secret.set': 'hinterlegt',
	'settings.secret.notSet': 'nicht hinterlegt',
	'settings.secret.keep': 'Leer lassen, um den hinterlegten Wert zu behalten',
	'settings.secret.remove': 'Entfernen',
	'settings.secret.keepStored': 'Doch behalten',
	'settings.secret.willRemove': 'Wird beim Speichern entfernt.',

	'settings.display.title': 'Darstellung',
	'settings.display.text': 'Sprache, Design und Farbthema gelten für diesen Browser.',

	'settings.general.title': 'Adresse',
	'settings.general.text':
		'Unter welcher Adresse Filmarr im Browser steht. Filmarr nimmt sie überall, wo es einen Link auf sich selbst herausgibt, zum Beispiel für den Rückweg von Keycloak.',
	'settings.general.publicUrl': 'Adresse von Filmarr',
	'settings.general.publicUrl.hint':
		'Zum Beispiel https://filmarr.example.org. Leer: Filmarr nimmt die Adresse der jeweiligen Anfrage.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
