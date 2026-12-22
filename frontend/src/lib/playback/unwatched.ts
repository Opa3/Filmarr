/**
 * The filters of "Nicht mehr angeschaut", kept in the address so that a view can be bookmarked:
 * `?idle=2m&by=…&kind=series&added=6m&size=10&requested=Anna&never=1&seasons=1&sort=watched`.
 * Spans are a number with `d` (days), `w` (weeks) or `m` (months).
 */
import type { TitleKind } from '#lib/api/titles.ts';
import type { UnwatchedQuery, UnwatchedSort } from '#lib/api/unwatched.ts';

export const units = ['d', 'w', 'm'] as const;
export type Unit = (typeof units)[number];

export interface Span {
	count: number;
	unit: Unit;
}

export const unwatchedSorts = ['size', 'watched', 'added'] as const;

export interface UnwatchedFilters {
	/** Not watched for this long; `null`: no limit. */
	idle: Span | null;
	never: boolean;
	/** Only this account's watching counts; empty: anybody's. */
	by: string;
	kind: TitleKind | 'all';
	/** Added longer ago than this; `null`: no limit. */
	added: Span | null;
	/** At least this many GB; `null`: any size. */
	size: number | null;
	requested: string;
	seasons: boolean;
	sort: UnwatchedSort;
}

export const noUnwatchedFilters: UnwatchedFilters = {
	idle: null,
	never: false,
	by: '',
	kind: 'all',
	added: null,
	size: null,
	requested: '',
	seasons: false,
	sort: 'size'
};

/** What the view starts with from the page "Wiedergaben": two months. */
export const twoMonths: Span = { count: 2, unit: 'm' };

export function readSpan(value: string | null): Span | null {
	const match = /^(\d{1,4})([dwm])$/.exec(value ?? '');
	if (!match) return null;
	const count = Number(match[1]);
	return count > 0 ? { count, unit: match[2] as Unit } : null;
}

export function spanText(span: Span): string {
	return `${span.count}${span.unit}`;
}

/** The moment `span` before `now`; months are calendar months. */
export function spanStart(span: Span, now: Date = new Date()): Date {
	const start = new Date(now.getTime());
	if (span.unit === 'm') start.setMonth(start.getMonth() - span.count);
	else start.setDate(start.getDate() - span.count * (span.unit === 'w' ? 7 : 1));
	return start;
}

export function readUnwatched(params: Pick<URLSearchParams, 'get'>): UnwatchedFilters {
	const kind = params.get('kind');
	const sort = params.get('sort');
	const size = Number(params.get('size'));
	return {
		idle: readSpan(params.get('idle')),
		never: params.get('never') === '1',
		by: params.get('by') ?? '',
		kind: kind === 'movie' || kind === 'series' ? kind : 'all',
		added: readSpan(params.get('added')),
		size: Number.isFinite(size) && size > 0 ? size : null,
		requested: params.get('requested') ?? '',
		seasons: params.get('seasons') === '1',
		sort: (unwatchedSorts as readonly string[]).includes(sort ?? '')
			? (sort as UnwatchedSort)
			: 'size'
	};
}

/** The query string for the address; the defaults stay out of it. */
export function unwatchedFilterSearch(filters: UnwatchedFilters): string {
	const params = new URLSearchParams();
	if (filters.idle) params.set('idle', spanText(filters.idle));
	if (filters.never) params.set('never', '1');
	if (filters.by) params.set('by', filters.by);
	if (filters.kind !== 'all') params.set('kind', filters.kind);
	if (filters.added) params.set('added', spanText(filters.added));
	if (filters.size !== null) params.set('size', String(filters.size));
	if (filters.requested) params.set('requested', filters.requested);
	if (filters.seasons) params.set('seasons', '1');
	if (filters.sort !== 'size') params.set('sort', filters.sort);
	const text = params.toString();
	return text ? `?${text}` : '';
}

export function isUnwatchedFiltered(filters: UnwatchedFilters): boolean {
	return unwatchedFilterSearch({ ...filters, sort: 'size', seasons: false }) !== '';
}

const GB = 1024 ** 3;

/**
 * What the API is asked for. Each sort has its own direction: the biggest, the longest unwatched
 * and the longest there come first.
 */
export function toUnwatchedQuery(
	filters: UnwatchedFilters,
	limit: number,
	offset = 0,
	now: Date = new Date()
): UnwatchedQuery {
	const query: UnwatchedQuery = {
		sort: filters.sort,
		descending: filters.sort === 'size',
		limit,
		offset
	};
	if (filters.idle) query.notSince = spanStart(filters.idle, now).toISOString();
	if (filters.never) query.never = true;
	if (filters.by) query.by = filters.by;
	if (filters.kind !== 'all') query.kind = filters.kind;
	if (filters.added) query.addedBefore = spanStart(filters.added, now).toISOString();
	if (filters.size !== null) query.minSize = Math.round(filters.size * GB);
	if (filters.requested) query.requestedBy = filters.requested;
	if (filters.seasons) query.perSeason = true;
	return query;
}
