import type de from './books.de.ts';

const messages: Record<keyof typeof de, string> = {
	'books.title': 'Book it is based on',
	'books.text': 'The book it is based on, according to Wikidata.',
	'books.by': 'by {authors}',
	'books.and': 'and',
	'books.series.position': 'Book {position} of the series “{series}”',
	'books.series.member': 'From the series “{series}”',
	'books.wholeSeries': 'Based on the whole series of books.',
	'books.source': 'View at Wikidata',
	'books.audiobook': 'Audiobook',
	'books.audiobook.narrators': 'read by {narrators}',
	'books.audiobook.owned': 'In the library',
	'books.audiobook.requested': 'Requested',
	'books.audiobook.open': 'Open in AudioARR',

	'books.settings.title': 'Books behind films and series',
	'books.settings.text':
		'Shows on the page of a film or series which book it is based on. The information comes from Wikidata.',
	'books.settings.enabled': 'Show the book it is based on',
	'books.settings.enabled.hint':
		'Off: Filmarr never asks Wikidata. On: Filmarr sends the title’s TMDB number there when somebody opens its page. Nothing else.'
};

export default messages;
