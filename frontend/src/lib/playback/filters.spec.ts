import { describe, expect, it } from 'vitest';
import { filterSearch, isFiltered, noFilters, readFilters, toQuery } from './filters.ts';

describe('the filters of the playbacks', () => {
	it('come from the address and go back into it', () => {
		const params = new URLSearchParams('q=dark&user=abc&kind=episode&days=30&title=7');
		const filters = readFilters(params);

		expect(filters).toEqual({ q: 'dark', user: 'abc', kind: 'episode', span: '30', title: 7 });
		expect(filterSearch(filters)).toBe('?q=dark&user=abc&kind=episode&days=30&title=7');
		expect(isFiltered(filters)).toBe(true);
	});

	it('leave the defaults out and ignore what they do not know', () => {
		expect(readFilters(new URLSearchParams('kind=music&days=12&title=x'))).toEqual(noFilters);
		expect(readFilters(new URLSearchParams('title=-3')).title).toBeNull();
		expect(filterSearch(noFilters)).toBe('');
		expect(isFiltered(noFilters)).toBe(false);
	});

	it('ask the API for a span from now', () => {
		const now = new Date('2026-12-10T12:00:00Z');

		const query = toQuery(
			{ ...noFilters, span: '7', user: 'abc', kind: 'movie', title: 4 },
			50,
			50,
			now
		);

		expect(query).toEqual({
			q: '',
			limit: 50,
			offset: 50,
			users: ['abc'],
			kind: 'movie',
			titleId: 4,
			since: '2026-12-03T12:00:00.000Z'
		});
		expect(toQuery(noFilters, 20, 0, now)).toEqual({ q: '', limit: 20, offset: 0 });
	});
});
