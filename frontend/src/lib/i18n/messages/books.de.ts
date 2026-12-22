/** Bücher zu Filmen und Serien: die Vorlage auf der Titelseite. */
const messages = {
	'books.title': 'Buchvorlage',
	'books.text': 'Das Buch, auf dem es beruht, laut Wikidata.',
	'books.by': 'von {authors}',
	'books.and': 'und',
	'books.series.position': 'Band {position} der Reihe „{series}“',
	'books.series.member': 'Aus der Reihe „{series}“',
	'books.wholeSeries': 'Beruht auf der ganzen Buchreihe.',
	'books.source': 'Bei Wikidata ansehen',
	'books.audiobook': 'Hörbuch',
	'books.audiobook.narrators': 'gelesen von {narrators}',
	'books.audiobook.owned': 'In der Bibliothek',
	'books.audiobook.requested': 'Angefragt',
	'books.audiobook.open': 'In AudioARR öffnen',

	'books.settings.title': 'Bücher zu Filmen und Serien',
	'books.settings.text':
		'Zeigt auf der Seite eines Films oder einer Serie, auf welchem Buch sie beruht. Die Angabe kommt von Wikidata.',
	'books.settings.enabled': 'Buchvorlage anzeigen',
	'books.settings.enabled.hint':
		'Aus: Filmarr fragt Wikidata nie. An: Filmarr schickt die TMDB-Nummer des Titels dorthin, sobald jemand seine Seite öffnet. Mehr nicht.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
