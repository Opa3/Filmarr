import { describe, expect, it } from 'vitest';
import {
	cleanupFilterSearch,
	noCleanupFilters,
	readCleanup,
	toSuggestionQuery
} from './filters.ts';

describe('cleanup filters', () => {
	it('reads what it writes, and nothing for the defaults', () => {
		const filters = { kind: 'series', rule: 'never', passed: true } as const;

		expect(cleanupFilterSearch(filters)).toBe('?kind=series&rule=never&passed=1');
		expect(readCleanup(new URLSearchParams(cleanupFilterSearch(filters)))).toEqual(filters);
		expect(cleanupFilterSearch(noCleanupFilters)).toBe('');
	});

	it('takes nothing it does not know from the address', () => {
		expect(readCleanup(new URLSearchParams('kind=book&rule=old&passed=yes'))).toEqual(
			noCleanupFilters
		);
	});

	it('asks the API with the filters', () => {
		expect(toSuggestionQuery({ kind: 'movie', rule: 'all', passed: false }, 50, 50)).toEqual({
			kind: 'movie',
			rule: undefined,
			dismissed: false,
			limit: 50,
			offset: 50
		});
	});
});
