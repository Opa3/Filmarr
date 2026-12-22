/**
 * "Einrichtung prüfen" on the page "System": one click looks at connections, download clients
 * with their categories, and folders. The sentences of the findings come from the backend.
 */
const messages = {
	'system.setup': 'Einrichtung prüfen',
	'system.setup.help':
		'Ein Klick fragt alle Dienste noch einmal und prüft, ob alles zusammenpasst: Verbindungen, Download-Clients mit ihren Kategorien und Ordner. Es wird nichts geändert.',
	'system.setup.intro':
		'Noch nicht geprüft. Sinnvoll nach der Einrichtung und nach jeder Änderung an Radarr, Sonarr oder den Download-Clients.',
	'system.setup.run': 'Jetzt prüfen',
	'system.setup.again': 'Noch einmal prüfen',
	'system.setup.running': 'Wird geprüft …',
	'system.setup.runningHelp':
		'Filmarr fragt alle Dienste und liest die Warteschlangen. Das dauert bis zu einer Minute.',
	'system.setup.checkedAt': 'Geprüft {when}',
	'system.setup.allFine': 'Alles passt zusammen.',
	'system.setup.summary': 'Fehler: {errors}, Warnungen: {warnings}.',
	'system.setup.examples': 'Zum Beispiel: {names}',
	'system.setup.fix': 'Beheben',
	'system.setup.area.connections': 'Verbindungen',
	'system.setup.area.categories': 'Download-Clients und Kategorien',
	'system.setup.area.paths': 'Ordner',
	'system.setup.status.ok': 'In Ordnung',
	'system.setup.status.warning': 'Warnung',
	'system.setup.status.error': 'Fehler',
	'system.setup.status.skipped': 'Nicht geprüft'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
