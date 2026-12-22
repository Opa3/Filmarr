/**
 * The book behind a film or series: backend/src/filmarr/api/v1/books.py,
 * docs/buchvorlagen.md.
 */
import { apiRequest } from './client.ts';

export interface BookSeries {
	/** The name of the series by language (`de`, `en`); one may be missing. */
	names: Record<string, string>;
	/** The place of the book in it: `"1"`. */
	position: string | null;
}

/** The audiobook of the book in AudioARR (docs/buchvorlagen.md). */
export interface Audiobook {
	asin: string;
	title: string;
	authors: string[];
	narrators: string[];
	language: string | null;
	/** Its page in AudioARR, under AudioARR's public address. */
	url: string;
	/** The book is in AudioARR's library. */
	owned: boolean;
	/** Somebody asked for it, it is not in the library yet. */
	requested: boolean;
}

export interface Book {
	/** The item at Wikidata (`Q190192`). */
	id: string;
	/** Its page at Wikidata. */
	url: string;
	/** The film or series is based on a whole series of books. */
	is_series: boolean;
	/** The title by language (`de`, `en`); one may be missing. */
	titles: Record<string, string>;
	authors: string[];
	series: BookSeries | null;
	/** The year the book first appeared. */
	year: number | null;
	/** Only while AudioARR is set up and has the book. */
	audiobook: Audiobook | null;
}

export interface Books {
	/**
	 * `off`: the switch is off, nobody was asked. `none`: no book known. `unavailable`:
	 * Wikidata did not answer.
	 */
	state: 'off' | 'none' | 'found' | 'unavailable';
	books: Book[];
}

export function getTitleBook(titleId: number): Promise<Books> {
	return apiRequest<Books>(`/titles/${titleId}/book`);
}
