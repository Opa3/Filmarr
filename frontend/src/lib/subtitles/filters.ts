/**
 * The filters of the page "Untertitel", kept in the address (`?kind=movie&language=de`), so the
 * way back and a reload show the same list.
 */
import type { GapQuery, GapSort } from '#lib/api/subtitles.ts';

export const gapSorts = ['since', 'name'] as const satisfies readonly GapSort[];
export type GapKind = 'all' | 'movie' | 'series';

export interface GapFilters {
	q: string;
	kind: GapKind;
	/** `de`, `en:forced`; empty: every language. */
	language: string;
	sort: GapSort;
}

export const noGapFilters: GapFilters = { q: '', kind: 'all', language: '', sort: 'since' };

const LANGUAGE = /^[a-z]{2,3}(:(forced|hi))?$/;

export function readGapFilters(params: Pick<URLSearchParams, 'get'>): GapFilters {
	const kind = params.get('kind');
	const language = params.get('language') ?? '';
	const sort = params.get('sort');
	return {
		q: (params.get('q') ?? '').trim(),
		kind: kind === 'movie' || kind === 'series' ? kind : 'all',
		language: LANGUAGE.test(language) ? language : '',
		sort: sort === 'name' ? 'name' : 'since'
	};
}

/** What the address holds; the defaults are left out. */
export function gapFilterSearch(filters: GapFilters): string {
	const params = new URLSearchParams();
	if (filters.q.trim()) params.set('q', filters.q.trim());
	if (filters.kind !== 'all') params.set('kind', filters.kind);
	if (filters.language) params.set('language', filters.language);
	if (filters.sort !== 'since') params.set('sort', filters.sort);
	const text = params.toString();
	return text ? `?${text}` : '';
}

export function isGapFiltered(filters: GapFilters): boolean {
	return filters.q.trim() !== '' || filters.kind !== 'all' || filters.language !== '';
}

export function toGapQuery(filters: GapFilters, limit: number, offset = 0): GapQuery {
	return {
		q: filters.q,
		kind: filters.kind === 'all' ? undefined : filters.kind,
		language: filters.language || undefined,
		sort: filters.sort,
		limit,
		offset
	};
}

/** Where Bazarr shows a film or a series, on the address it is reached at. */
export function bazarrLink(base: string, kind: 'movie' | 'series', serviceId: number): string {
	const root = base.replace(/\/+$/, '');
	return `${root}/${kind === 'movie' ? 'movies' : 'series'}/${serviceId}`;
}
