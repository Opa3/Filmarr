/**
 * The filters of the page "Aufräumen", kept in the address (`?kind=movie&rule=never&passed=1`),
 * so a link leads straight to a choice.
 */
import { cleanupRules, type CleanupRule, type SuggestionQuery } from '#lib/api/cleanup.ts';

export interface CleanupFilters {
	kind: 'all' | 'movie' | 'series';
	rule: CleanupRule | 'all';
	/** Show what was passed over instead of the suggestions. */
	passed: boolean;
}

export const noCleanupFilters: CleanupFilters = { kind: 'all', rule: 'all', passed: false };

export function readCleanup(params: Pick<URLSearchParams, 'get'>): CleanupFilters {
	const kind = params.get('kind');
	const rule = params.get('rule');
	return {
		kind: kind === 'movie' || kind === 'series' ? kind : 'all',
		rule: cleanupRules.includes(rule as CleanupRule) ? (rule as CleanupRule) : 'all',
		passed: params.get('passed') === '1'
	};
}

export function cleanupFilterSearch(filters: CleanupFilters): string {
	const params = new URLSearchParams();
	if (filters.kind !== 'all') params.set('kind', filters.kind);
	if (filters.rule !== 'all') params.set('rule', filters.rule);
	if (filters.passed) params.set('passed', '1');
	const search = params.toString();
	return search ? `?${search}` : '';
}

export function toSuggestionQuery(
	filters: CleanupFilters,
	limit: number,
	offset = 0
): SuggestionQuery {
	return {
		kind: filters.kind === 'all' ? undefined : filters.kind,
		rule: filters.rule === 'all' ? undefined : filters.rule,
		dismissed: filters.passed,
		limit,
		offset
	};
}
