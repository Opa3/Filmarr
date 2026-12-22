import { describe, expect, it } from 'vitest';
import {
	bazarrLink,
	gapFilterSearch,
	isGapFiltered,
	noGapFilters,
	readGapFilters,
	toGapQuery
} from './filters.ts';

describe('readGapFilters', () => {
	it('reads what the address holds', () => {
		const filters = readGapFilters(
			new URLSearchParams('q=%20Shogun%20&kind=series&language=en:forced&sort=name')
		);

		expect(filters).toEqual({ q: 'Shogun', kind: 'series', language: 'en:forced', sort: 'name' });
	});

	it('falls back to the defaults for what it does not know', () => {
		const filters = readGapFilters(new URLSearchParams('kind=episode&language=German&sort=size'));

		expect(filters).toEqual(noGapFilters);
	});
});

describe('gapFilterSearch', () => {
	it('leaves the defaults out', () => {
		expect(gapFilterSearch(noGapFilters)).toBe('');
	});

	it('writes what differs, so reading it gives the same filters', () => {
		const filters = { q: 'Fallen', kind: 'movie', language: 'de:hi', sort: 'name' } as const;

		expect(readGapFilters(new URLSearchParams(gapFilterSearch(filters)))).toEqual(filters);
	});
});

describe('isGapFiltered', () => {
	it('counts search, kind and language, not the order', () => {
		expect(isGapFiltered({ ...noGapFilters, sort: 'name' })).toBe(false);
		expect(isGapFiltered({ ...noGapFilters, q: ' x ' })).toBe(true);
		expect(isGapFiltered({ ...noGapFilters, kind: 'movie' })).toBe(true);
		expect(isGapFiltered({ ...noGapFilters, language: 'de' })).toBe(true);
	});
});

describe('toGapQuery', () => {
	it('asks for everything when nothing is filtered', () => {
		expect(toGapQuery(noGapFilters, 50)).toEqual({
			q: '',
			kind: undefined,
			language: undefined,
			sort: 'since',
			limit: 50,
			offset: 0
		});
	});

	it('hands on kind, language and where the next page starts', () => {
		const query = toGapQuery({ ...noGapFilters, kind: 'series', language: 'en' }, 50, 100);

		expect(query).toMatchObject({ kind: 'series', language: 'en', offset: 100 });
	});
});

describe('bazarrLink', () => {
	it('leads to the film or the series in Bazarr', () => {
		expect(bazarrLink('http://bazarr:6767/', 'movie', 41)).toBe('http://bazarr:6767/movies/41');
		expect(bazarrLink('https://subs.example.org/bazarr', 'series', 3)).toBe(
			'https://subs.example.org/bazarr/series/3'
		);
	});
});
