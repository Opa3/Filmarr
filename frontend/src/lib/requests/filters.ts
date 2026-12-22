/**
 * The filters of the page "Anfragen", kept in the address so that the way back and a reload
 * show the same list.
 */
import { requestFilters, type RequestFilter, type RequestQuery } from '#lib/api/requests.ts';
import type { TitleKind } from '#lib/api/titles.ts';

export interface RequestFilters {
	only: RequestFilter;
	kind: TitleKind | 'all';
	/** Who asked; empty: everybody. */
	person: string;
}

export const noRequestFilters: RequestFilters = { only: 'all', kind: 'all', person: '' };

export function readRequestFilters(params: Pick<URLSearchParams, 'get'>): RequestFilters {
	const only = params.get('only');
	const kind = params.get('kind');
	return {
		only: (requestFilters as readonly string[]).includes(only ?? '')
			? (only as RequestFilter)
			: 'all',
		kind: kind === 'movie' || kind === 'series' ? kind : 'all',
		person: params.get('person')?.trim() ?? ''
	};
}

/** The query string for the address; the defaults stay out of it. */
export function requestFilterSearch(filters: RequestFilters): string {
	const params = new URLSearchParams();
	if (filters.only !== 'all') params.set('only', filters.only);
	if (filters.kind !== 'all') params.set('kind', filters.kind);
	if (filters.person) params.set('person', filters.person);
	const text = params.toString();
	return text ? `?${text}` : '';
}

export function isRequestFiltered(filters: RequestFilters): boolean {
	return filters.only !== 'all' || filters.kind !== 'all' || filters.person !== '';
}

export function toRequestQuery(filters: RequestFilters, limit: number, offset = 0): RequestQuery {
	const query: RequestQuery = { only: filters.only, limit, offset };
	if (filters.kind !== 'all') query.kind = filters.kind;
	if (filters.person) query.requestedBy = filters.person;
	return query;
}
