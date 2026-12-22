/** Texts that belong to no single area. */
const messages = {
	'app.name': 'Filmarr',
	'error.http': 'Die Anfrage ist fehlgeschlagen (HTTP {status}).',
	'error.network': 'Filmarr ist nicht erreichbar.',

	'common.loading': 'Wird geladen …',
	'common.retry': 'Erneut versuchen',
	'common.copy': 'Kopieren',
	'common.copied': 'Kopiert',

	'language.label': 'Sprache',
	'theme.label': 'Design',
	'theme.short.system': 'System',
	'theme.short.light': 'Hell',
	'theme.short.dark': 'Dunkel',

	'palette.label': 'Farbthema',
	'palette.graphit.name': 'Graphit',
	'palette.graphit.text': 'Das Standard-Design: Graphit und Papier, die Poster bringen die Farbe.',
	'palette.espresso.name': 'Espresso',
	'palette.espresso.text': 'Kaffeebraun mit Karamell, hell wie Milchkaffee.',
	'palette.hermes.name': 'Hermes Teal',
	'palette.hermes.text': 'Tiefes Petrol mit Creme und Gold, wie das Hermes-Dashboard.',
	'palette.nous.name': 'Nous Blau',
	'palette.nous.text': 'Klares Blau auf kühlem Grund, wie Nous Blue von Hermes.',
	'palette.midnight.name': 'Midnight',
	'palette.midnight.text': 'Tiefes Blauviolett mit zartem Lavendel.',
	'palette.ember.name': 'Ember',
	'palette.ember.text': 'Glutorange auf dunklem Braun, hell wie warmes Pergament.',
	'palette.rose.name': 'Rosé',
	'palette.rose.text': 'Zartes Rosa auf warmem Elfenbein, dunkel in Beerentönen.',
	'palette.wald.name': 'Wald',
	'palette.wald.text': 'Salbeigrün und Moos, ruhig und augenschonend.',

	'duration.days': '{count} T',
	'duration.hours': '{count} Std',
	'duration.minutes': '{count} Min',
	'duration.seconds': '{count} Sek'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
