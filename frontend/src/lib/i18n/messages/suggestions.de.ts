/** „Vorschläge“: Filme und Serien aus dem Verlauf und aus eigenen Worten (FP-23.1). */
const messages = {
	'suggestions.nav': 'Vorschläge',
	'suggestions.title': 'Vorschläge',
	'suggestions.note': 'Was ihr als Nächstes sehen könntet, aus dem, was ihr gesehen habt.',
	'suggestions.off.title': 'Die Vorschläge sind ausgeschaltet',
	'suggestions.off.text':
		'Sie brauchen einen KI-Anbieter und den Schalter „Vorschläge“ unter Einstellungen → KI.',
	'suggestions.off.link': 'Zu den Einstellungen',
	'suggestions.form.title': 'Was darf es sein?',
	'suggestions.form.text':
		'Die KI schaut sich an, was gesehen wurde, und macht Vorschläge. Sie entscheidet nichts: Angefragt wird nur, was du anklickst.',
	'suggestions.scope': 'Woher',
	'suggestions.scope.new': 'Neu für euch',
	'suggestions.scope.library': 'Aus der Mediathek',
	'suggestions.kind': 'Was',
	'suggestions.kind.any': 'Beides',
	'suggestions.kind.movie': 'Filme',
	'suggestions.kind.series': 'Serien',
	'suggestions.person': 'Für wen',
	'suggestions.person.all': 'Alle zusammen',
	'suggestions.person.nothing': 'noch nichts gesehen',
	'suggestions.person.none':
		'Hier erscheinen die Konten aus Jellyfin, sobald Filmarr Wiedergaben gelesen hat (Einstellungen → Wiedergaben).',
	'suggestions.wish': 'In eigenen Worten (freiwillig)',
	'suggestions.wish.placeholder':
		'Wir haben einen geselligen Abend, schlag uns etwas Lustiges vor.',
	'suggestions.wish.hint':
		'Der Satz zählt mehr als der Verlauf. Ohne Satz richtet sich die KI nur nach dem, was gesehen wurde.',
	'suggestions.ask': 'Vorschläge holen',
	'suggestions.asking': 'Einen Moment …',
	'suggestions.asking.text': 'Die KI denkt nach, das kann eine halbe Minute dauern.',
	'suggestions.failed': 'Das hat nicht geklappt.',
	'suggestions.result.title': 'Vorschläge',
	'suggestions.result.none':
		'Nichts, das noch passt: Alles, was die KI nannte, ist schon da, angefragt oder gesehen. Frag anders oder später noch einmal.',
	'suggestions.understood': 'Verstanden als: {text}',
	'suggestions.history': 'Die KI hat {count} gesehene Titel angesehen.',
	'suggestions.audiobooks': 'Dazu {count} gehörte Hörbücher aus AudioARR.',
	'suggestions.leftOut':
		'{count} weitere Vorschläge fielen weg: nicht in Seerr gefunden, schon da, schon angefragt oder schon gesehen.',
	'suggestions.based': 'Passt zu: {titles}',
	'suggestions.open': 'Öffnen',
	'suggestions.request': 'Anfragen',
	'suggestions.request.busy': 'Wird angefragt …',
	'suggestions.request.done': 'Angefragt',
	'suggestions.request.waiting': 'Angefragt, wartet in Seerr auf Freigabe ({reason})',
	'suggestions.request.available': 'Ist schon in Jellyfin',
	'suggestions.request.already_requested': 'Ist schon angefragt',
	'suggestions.request.nothing_to_request': 'Es gibt nichts Neues zu holen',
	'suggestions.settings.title': 'Vorschläge',
	'suggestions.settings.text':
		'Die Seite „Vorschläge“: Filme und Serien aus dem Verlauf und aus eigenen Worten. Sie nutzt den Anbieter oben und ist nach der Installation aus.',
	'suggestions.settings.enabled': 'Vorschläge einschalten',
	'suggestions.settings.enabled.hint':
		'Zeigt die Seite in der Navigation. Ein Aufruf kostet nach den Grenzen oben; er läuft nur, wenn jemand auf der Seite fragt.',
	'suggestions.settings.count': 'Vorschläge pro Aufruf',
	'suggestions.settings.count.hint':
		'Die KI wird nach doppelt so vielen gefragt, weil danach einige wegfallen (nicht gefunden, schon da, schon angefragt).',
	'suggestions.settings.history': 'Gesehene Titel, die die KI kennt',
	'suggestions.settings.history.hint':
		'Die zuletzt gesehenen Titel gehen als Geschmack an die KI. Mehr macht die Antwort besser und den Aufruf teurer.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
