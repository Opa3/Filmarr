import { describe, expect, it } from 'vitest';
import {
	isUnwatchedFiltered,
	noUnwatchedFilters,
	readSpan,
	readUnwatched,
	spanStart,
	toUnwatchedQuery,
	unwatchedFilterSearch
} from './unwatched.ts';

describe('the filters of "Nicht mehr angeschaut"', () => {
	it('read spans of days, weeks and months', () => {
		expect(readSpan('60d')).toEqual({ count: 60, unit: 'd' });
		expect(readSpan('8w')).toEqual({ count: 8, unit: 'w' });
		expect(readSpan('2m')).toEqual({ count: 2, unit: 'm' });
		expect(readSpan('0m')).toBeNull();
		expect(readSpan('2y')).toBeNull();
		expect(readSpan(null)).toBeNull();
	});

	it('count months as calendar months', () => {
		const now = new Date('2026-12-10T12:00:00Z');

		expect(spanStart({ count: 2, unit: 'm' }, now).toISOString()).toBe('2026-10-10T12:00:00.000Z');
		expect(spanStart({ count: 2, unit: 'w' }, now).toISOString()).toBe('2026-11-26T12:00:00.000Z');
		expect(spanStart({ count: 3, unit: 'd' }, now).toISOString()).toBe('2026-12-07T12:00:00.000Z');
	});

	it('come from the address and go back into it', () => {
		const search =
			'?idle=2m&never=1&by=u1&kind=series&added=6m&size=10&requested=Anna&seasons=1&sort=watched';
		const filters = readUnwatched(new URLSearchParams(search));

		expect(filters).toEqual({
			idle: { count: 2, unit: 'm' },
			never: true,
			by: 'u1',
			kind: 'series',
			added: { count: 6, unit: 'm' },
			size: 10,
			requested: 'Anna',
			seasons: true,
			sort: 'watched'
		});
		expect(unwatchedFilterSearch(filters)).toBe(search);
		expect(isUnwatchedFiltered(filters)).toBe(true);
	});

	it('leave out the defaults and what they do not know', () => {
		const filters = readUnwatched(new URLSearchParams('?kind=music&size=-2&sort=name&idle=x'));

		expect(filters).toEqual(noUnwatchedFilters);
		expect(unwatchedFilterSearch(filters)).toBe('');
		expect(isUnwatchedFiltered({ ...noUnwatchedFilters, seasons: true, sort: 'added' })).toBe(
			false
		);
	});

	it('ask the API with moments from now and each sort in its direction', () => {
		const now = new Date('2026-12-10T12:00:00Z');
		const filters = readUnwatched(new URLSearchParams('?idle=2m&added=8w&size=1.5&sort=added'));

		expect(toUnwatchedQuery(filters, 50, 0, now)).toEqual({
			sort: 'added',
			descending: false,
			limit: 50,
			offset: 0,
			notSince: '2026-10-10T12:00:00.000Z',
			addedBefore: '2026-10-15T12:00:00.000Z',
			minSize: 1610612736
		});
		expect(toUnwatchedQuery(noUnwatchedFilters, 20, 20, now)).toEqual({
			sort: 'size',
			descending: true,
			limit: 20,
			offset: 20
		});
	});
});
