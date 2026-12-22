/** Personen: wer in Seerr, Jellyfin, Filmarr und im Chat dieselbe ist (FP-22). */
const messages = {
	'people.tab': 'Personen',
	'people.error': 'Die Personen ließen sich nicht laden.',
	'people.intro':
		'Eine Person fasst ihre Konten in Seerr, Jellyfin und Filmarr zusammen. Anfragen und Wiedergaben zeigen dann ihren Namen statt der einzelnen Konten.',

	'people.kind.seerr': 'Seerr',
	'people.kind.jellyfin': 'Jellyfin',
	'people.kind.login': 'Anmeldung',
	'people.kind.chat': 'Chat',
	'people.account.gone': 'nicht mehr da',
	'people.account.admin': 'Admin',
	'people.account.local': 'lokal',
	'people.account.oidc': 'Keycloak',
	'people.account.remove': '{account} entfernen',

	'people.suggestions.title': 'Vorschläge',
	'people.suggestions.text':
		'Diese Konten gehören wohl zusammen. Übernehmen legt die Person an, Anpassen öffnet sie zum Ändern.',
	'people.suggestion.new': 'Neue Person',
	'people.suggestion.add': 'Zu {name} hinzufügen',
	'people.suggestion.reason.seerr_jellyfin': 'Seerr kennt das Jellyfin-Konto',
	'people.suggestion.reason.email': 'gleiche E-Mail-Adresse in Seerr und Keycloak',
	'people.suggestion.reason.name': 'gleicher Name bei Anmeldung und Jellyfin',
	'people.suggestion.accept': 'Übernehmen',
	'people.suggestion.adjust': 'Anpassen',

	'people.list.title': 'Personen',
	'people.list.text': 'Jedes Konto gehört zu höchstens einer Person.',
	'people.list.add': 'Person anlegen',
	'people.list.empty.title': 'Noch keine Personen',
	'people.list.empty.text':
		'Lege eine Person an oder übernimm einen Vorschlag. Ohne Personen zeigt Filmarr die Namen der Konten.',
	'people.list.noAccounts': 'Keine Konten',
	'people.edit': 'Bearbeiten',
	'people.delete': 'Entfernen',
	'people.deleteConfirm': 'Wirklich entfernen',
	'people.keep': 'Behalten',
	'people.deleteHint':
		'Filmarr vergisst nur die Zuordnung. Die Konten in Seerr, Jellyfin und Keycloak bleiben.',

	'people.editor.new': 'Neue Person',
	'people.editor.edit': '{name} bearbeiten',
	'people.editor.text':
		'Name und Konten. Ein Konto, das schon einer anderen Person gehört, ist ausgegraut.',
	'people.editor.name': 'Name',
	'people.editor.accounts': 'Konten',
	'people.editor.none': 'Noch kein Konto.',
	'people.editor.add': 'Konto hinzufügen',
	'people.editor.choose': 'Konto wählen …',
	'people.editor.taken': '{account} (gehört zu {person})',
	'people.editor.chat': 'Name im Chat',
	'people.editor.chat.hint':
		'Wie Hermes die Person nennt, zum Beispiel die Matrix-Kennung @anna:example.org.',
	'people.editor.chat.add': 'Hinzufügen',
	'people.editor.seerrMissing': 'Seerr ist nicht verbunden, seine Konten fehlen in der Liste.',
	'people.editor.seerrError':
		'Seerr hat nicht geantwortet, seine Konten fehlen in der Liste: {message}',
	'people.editor.cancel': 'Abbrechen',
	'people.editor.save': 'Speichern',
	'people.editor.saving': 'Wird gespeichert …',

	'people.editor.hermes': 'Über Hermes',
	'people.hermes.none': 'Nichts',
	'people.hermes.request': 'Suchen und anfragen',
	'people.hermes.admin': 'Alles, wie ein Admin',
	'people.hermes.none.hint': 'Hermes lehnt alles ab, was die Person schreibt.',
	'people.hermes.request.hint':
		'Anfragen unter dem eigenen Seerr-Konto, mit dessen Rechten in Seerr. Sieht und bricht nur eigene Anfragen ab, keine Eingriffe, kein Löschen, keine Rückmeldungen.',
	'people.hermes.admin.hint':
		'Alles, was Hermes kann. Anfragen sind sofort freigegeben; Eingriffe und Löschen nur mit ihren Schaltern unter Hermes.',
	'people.hermes.off':
		'Gilt erst, wenn unter Einstellungen → Hermes „Personen unterscheiden“ an ist.',
	'people.hermes.badge.request': 'Hermes: anfragen',
	'people.hermes.badge.admin': 'Hermes: alles',
	'people.hermes.noAdmin':
		'„Personen unterscheiden“ ist an, aber keine Person mit Namen im Chat darf über Hermes alles. Dann lehnt Hermes auch deine Nachrichten ab.',

	'people.problem.taken': '{account} gehört schon zu {person}.',
	'people.problem.invalid': 'Ein Konto passt nicht zu seiner Art: {message}',
	'people.problem.other': 'Das ging nicht: {message}'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
