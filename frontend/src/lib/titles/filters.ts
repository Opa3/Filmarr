/**
 * The filters of the page "Filme & Serien", kept in the address so that the way back and a
 * reload show the same list.
 */
import type { TitleKind, TitleQuery, TitleSort } from '#lib/api/titles.ts';
import { statusGroups, type StatusGroup } from './status.ts';

export const shows = ['all', 'waiting', 'loading', 'there', 'problem', 'idle', 'removed'] as const;
export type Show = (typeof shows)[number];

export const sorts = ['name', 'added', 'changed', 'year'] as const;

export interface TitleFilters {
	q: string;
	kind: TitleKind | 'all';
	show: Show;
	sort: TitleSort;
}

export const noFilters: TitleFilters = { q: '', kind: 'all', show: 'all', sort: 'name' };

function pick<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
	return value !== null && (allowed as readonly string[]).includes(value) ? (value as T) : fallback;
}

export function readFilters(params: Pick<URLSearchParams, 'get'>): TitleFilters {
	return {
		q: params.get('q') ?? '',
		kind: pick(params.get('kind'), ['all', 'movie', 'series'] as const, 'all'),
		show: pick(params.get('show'), shows, 'all'),
		sort: pick(params.get('sort'), sorts, 'name')
	};
}

/** The query string for the address; the defaults stay out of it. */
export function filterSearch(filters: TitleFilters): string {
	const params = new URLSearchParams();
	if (filters.q.trim()) params.set('q', filters.q.trim());
	if (filters.kind !== 'all') params.set('kind', filters.kind);
	if (filters.show !== 'all') params.set('show', filters.show);
	if (filters.sort !== 'name') params.set('sort', filters.sort);
	const text = params.toString();
	return text ? `?${text}` : '';
}

export function isFiltered(filters: TitleFilters): boolean {
	return filters.q.trim() !== '' || filters.kind !== 'all' || filters.show !== 'all';
}

/** What the API is asked for. Names sort A to Z, everything else newest first. */
export function toQuery(filters: TitleFilters, limit: number, offset = 0): TitleQuery {
	const query: TitleQuery = {
		q: filters.q,
		sort: filters.sort,
		descending: filters.sort !== 'name',
		limit,
		offset
	};
	if (filters.kind !== 'all') query.kind = filters.kind;
	if (filters.show === 'problem') query.problem = true;
	else if (filters.show === 'removed') query.status = ['removed'];
	else if (filters.show !== 'all') query.status = statusGroups[filters.show as StatusGroup];
	return query;
}
