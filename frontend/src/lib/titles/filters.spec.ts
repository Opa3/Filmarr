import { describe, expect, it } from 'vitest';
import { filterSearch, noFilters, readFilters, toQuery } from './filters.ts';

describe('the filters of the list', () => {
	it('go into the address without their defaults and come back from it', () => {
		const filters = { q: ' dune ', kind: 'movie', show: 'loading', sort: 'added' } as const;
		const search = filterSearch(filters);

		expect(search).toBe('?q=dune&kind=movie&show=loading&sort=added');
		expect(readFilters(new URLSearchParams(search))).toEqual({ ...filters, q: 'dune' });
		expect(filterSearch(noFilters)).toBe('');
	});

	it('ignore values from the address they do not know', () => {
		expect(readFilters(new URLSearchParams('?kind=book&show=x&sort=size'))).toEqual(noFilters);
	});

	it('ask the API for the statuses of a filter, a problem or the removed ones', () => {
		expect(toQuery({ ...noFilters, show: 'there' }, 48)).toMatchObject({
			status: ['partial', 'available', 'complete'],
			sort: 'name',
			descending: false
		});
		expect(toQuery({ ...noFilters, show: 'problem', sort: 'changed' }, 48, 96)).toMatchObject({
			problem: true,
			descending: true,
			offset: 96
		});
		expect(toQuery({ ...noFilters, show: 'removed' }, 48).status).toEqual(['removed']);
		expect(toQuery(noFilters, 48).status).toBeUndefined();
	});
});
