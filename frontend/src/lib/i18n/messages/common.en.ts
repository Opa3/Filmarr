import type de from './common.de.ts';

const messages: Record<keyof typeof de, string> = {
	'app.name': 'Filmarr',
	'error.http': 'The request failed (HTTP {status}).',
	'error.network': 'Filmarr cannot be reached.',

	'common.loading': 'Loading …',
	'common.retry': 'Try again',
	'common.copy': 'Copy',
	'common.copied': 'Copied',

	'language.label': 'Language',
	'theme.label': 'Theme',
	'theme.short.system': 'System',
	'theme.short.light': 'Light',
	'theme.short.dark': 'Dark',

	'palette.label': 'Colour theme',
	'palette.graphit.name': 'Graphite',
	'palette.graphit.text': 'The default look: graphite and paper, the posters bring the colour.',
	'palette.espresso.name': 'Espresso',
	'palette.espresso.text': 'Coffee brown with caramel, light as a latte.',
	'palette.hermes.name': 'Hermes Teal',
	'palette.hermes.text': 'Deep teal with cream and gold, like the Hermes dashboard.',
	'palette.nous.name': 'Nous Blue',
	'palette.nous.text': 'Clear blue on a cool ground, like Nous Blue from Hermes.',
	'palette.midnight.name': 'Midnight',
	'palette.midnight.text': 'Deep blue-violet with soft lavender.',
	'palette.ember.name': 'Ember',
	'palette.ember.text': 'Ember orange on dark brown, light as warm parchment.',
	'palette.rose.name': 'Rosé',
	'palette.rose.text': 'Soft pink on warm ivory, berry tones in the dark.',
	'palette.wald.name': 'Forest',
	'palette.wald.text': 'Sage and moss green, calm and easy on the eyes.',

	'duration.days': '{count} d',
	'duration.hours': '{count} h',
	'duration.minutes': '{count} min',
	'duration.seconds': '{count} s'
};

export default messages;
