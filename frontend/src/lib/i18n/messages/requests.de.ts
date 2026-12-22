/** Requests from Seerr and deciding them (FP-12). */
const messages = {
	'requests.nav': 'Anfragen',
	'requests.title': 'Anfragen',
	'requests.count': 'Anfragen: {total}',
	'requests.only': 'Stand',
	'requests.only.all': 'Alle',
	'requests.only.waiting': 'Wartet',
	'requests.only.working': 'In Arbeit',
	'requests.only.there': 'Da',
	'requests.only.problem': 'Problem',
	'requests.person': 'Von {person}',
	'requests.person.filter': 'Nur Anfragen von {person}',
	'requests.person.clear': 'Alle Personen zeigen',
	'requests.by': 'von',
	'requests.decidedBy': 'entschieden von {person}',
	'requests.auto': 'automatisch von der Merkliste',
	'requests.more': 'Mehr zeigen ({shown} von {total})',
	'requests.error': 'Die Anfragen ließen sich nicht laden.',
	'requests.reset': 'Filter zurücksetzen',
	'requests.none.title': 'Keine passende Anfrage',
	'requests.none.text': 'Mit diesen Filtern gibt es keine Anfrage.',
	'requests.empty.title': 'Noch keine Anfragen',
	'requests.empty.text':
		'Sobald jemand in Seerr einen Film oder eine Serie anfragt, steht die Anfrage hier, mit Person und Stand.',

	'requests.status.pending': 'Wartet auf Freigabe',
	'requests.status.approved': 'Freigegeben',
	'requests.status.declined': 'Abgelehnt',
	'requests.status.failed': 'Fehlgeschlagen',
	'requests.status.completed': 'Erledigt',

	'requests.decide.approve': 'Freigeben',
	'requests.decide.approveTitle': '„{name}“ freigeben',
	'requests.decide.decline': 'Ablehnen',
	'requests.decide.declineTitle': '„{name}“ ablehnen',
	'requests.decide.declineNow': 'Jetzt ablehnen',
	'requests.decide.cancel': 'Abbrechen',
	'requests.decide.reason': 'Grund (steht im Verlauf von Filmarr)',
	'requests.decide.reasonPlaceholder': 'Zum Beispiel: haben wir schon',
	'requests.decide.csrf':
		'Seerr lässt keine Änderung von außen zu, solange sein CSRF-Schutz an ist. Schalte ihn in Seerr unter Einstellungen, Netzwerk aus oder entscheide dort.',
	'requests.decide.auth':
		'Seerr lässt Filmarr nicht herein. Prüfe den API-Schlüssel in den Verbindungen.',
	'requests.decide.noSeerr': 'Es ist keine Verbindung zu Seerr eingerichtet.',
	'requests.decide.gone': 'Diese Anfrage gibt es in Seerr nicht mehr.',
	'requests.decide.decided': 'Die Anfrage wartet nicht mehr, jemand hat sie schon entschieden.',
	'requests.decide.refused': 'Seerr sagt nein: {message}',
	'requests.decide.unreachable': 'Seerr ist gerade nicht erreichbar.',
	'requests.decide.failed': 'Das ging nicht durch. Versuch es gleich noch einmal.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
