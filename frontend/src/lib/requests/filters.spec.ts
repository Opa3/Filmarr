import { describe, expect, it } from 'vitest';
import {
	isRequestFiltered,
	noRequestFilters,
	readRequestFilters,
	requestFilterSearch,
	toRequestQuery
} from './filters.ts';

describe('the filters of the requests', () => {
	it('go into the address without their defaults and come back from it', () => {
		const filters = { only: 'working', kind: 'movie', person: 'Mara' } as const;
		const search = requestFilterSearch(filters);

		expect(search).toBe('?only=working&kind=movie&person=Mara');
		expect(readRequestFilters(new URLSearchParams(search))).toEqual(filters);
		expect(requestFilterSearch(noRequestFilters)).toBe('');
		expect(isRequestFiltered(noRequestFilters)).toBe(false);
	});

	it('ignore values from the address they do not know', () => {
		expect(readRequestFilters(new URLSearchParams('?only=open&kind=book'))).toEqual(
			noRequestFilters
		);
	});

	it('ask the API for the person and the kind', () => {
		expect(toRequestQuery({ only: 'there', kind: 'series', person: 'Mara' }, 50, 100)).toEqual({
			only: 'there',
			kind: 'series',
			requestedBy: 'Mara',
			limit: 50,
			offset: 100
		});
	});
});
