/** Der Hinweis auf neue Versionen (docs/updates.md): Karte auf der Systemseite, Zeichen oben und Einstellungen. */
const messages = {
	'updates.title': 'Updates',
	'updates.text': 'Ob es eine neuere Version von Filmarr gibt, mit dem, was neu ist.',
	'updates.settings': 'Einstellungen',
	'updates.check': 'Jetzt prüfen',
	'updates.checking': 'Wird geprüft …',
	'updates.failed': 'Die Updates ließen sich nicht abfragen.',
	'updates.nav': 'Update {version}',
	'updates.nav.title': 'Filmarr {version} ist da. Zeigt, was neu ist.',

	'updates.off.title': 'Der Update-Hinweis ist aus',
	'updates.off.text':
		'Filmarr fragt dann GitHub nicht. Einschalten kannst du ihn in den Einstellungen unter Verbindungen.',

	'updates.status.needs_token':
		'GitHub zeigt das Repository nicht. Ist es privat, braucht Filmarr ein Token, das es lesen darf.',
	'updates.status.token_rejected':
		'GitHub hat das Token abgelehnt. Es ist falsch, abgelaufen oder darf dieses Repository nicht lesen.',
	'updates.status.rate_limited':
		'GitHub nimmt gerade keine Anfragen an (Limit erreicht). Später noch einmal prüfen oder ein Token eintragen.',
	'updates.status.unreachable': 'GitHub ist von Filmarr aus nicht erreichbar.',
	'updates.status.invalid': 'GitHub hat unerwartet geantwortet.',

	'updates.upToDate': 'Filmarr ist auf dem neuesten Stand ({version}).',
	'updates.checked': 'Geprüft {when}',
	'updates.unknownVersion':
		'Die laufende Version ({version}) ist keine Release-Version, deshalb wird nichts verglichen. Neueste Version auf GitHub: {latest}.',

	'updates.available': 'Filmarr {version} ist da',
	'updates.installed': 'Installiert ist {version}',
	'updates.published': 'veröffentlicht {when}',

	'updates.how.title': 'So aktualisierst du',
	'updates.how.compose': 'Im Compose-Eintrag von {service} diese Zeile eintragen',
	'updates.how.start': 'Dann neu starten (YAMS)',
	'updates.how.docker': 'Ohne YAMS: {command}',
	'updates.how.note':
		'Beim Start legt Filmarr vor jeder Datenbankänderung eine Kopie an. Was sich geändert hat, steht unten.',
	'updates.changes': 'Was neu ist',
	'updates.noNotes': 'Zu dieser Version gibt es keine Beschreibung.',
	'updates.openRelease': 'Auf GitHub ansehen',

	'updates.settings.title': 'Update-Hinweis',
	'updates.settings.text':
		'Filmarr fragt GitHub, ob es eine neuere Version gibt, und zeigt sie oben in der Leiste und auf der Systemseite, mit dem, was neu ist, und der Zeile für den Compose-Eintrag. Installiert wird nichts.',
	'updates.settings.enabled': 'Auf neue Versionen hinweisen',
	'updates.settings.enabled.hint':
		'Aus: Filmarr fragt GitHub nicht. An: höchstens alle sechs Stunden, „Jetzt prüfen“ auf der Systemseite fragt sofort.',
	'updates.settings.token': 'GitHub-Token (optional)',
	'updates.settings.token.hint':
		'Für ein öffentliches Repository nicht nötig. Nur wenn das Repository privat ist oder GitHub Anfragen ohne Token begrenzt: auf GitHub unter Settings → Developer settings → Fine-grained tokens eins anlegen, nur für Opa3/Filmarr, mit dem Recht „Contents: Read-only“. Es geht nur an api.github.com.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
