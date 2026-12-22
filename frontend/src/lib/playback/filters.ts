/**
 * The filters of the page "Wiedergaben", kept in the address so that the way back and a reload
 * show the same list, and a link can lead to one person's playbacks.
 */
import type { PlaybackQuery } from '#lib/api/playback.ts';

export const kinds = ['all', 'movie', 'episode'] as const;
export type PlaybackKind = (typeof kinds)[number];

/** How far back the list reaches, in days; `all`: no limit. */
export const spans = ['all', '1', '7', '30', '90', '365'] as const;
export type Span = (typeof spans)[number];

export interface PlaybackFilters {
	q: string;
	/** An account of Jellyfin, by its id; empty: everyone. */
	user: string;
	kind: PlaybackKind;
	span: Span;
	/** One film or series, by its id in Filmarr; `null`: all. */
	title: number | null;
}

export const noFilters: PlaybackFilters = {
	q: '',
	user: '',
	kind: 'all',
	span: 'all',
	title: null
};

function titleId(value: string | null): number | null {
	const id = Number(value);
	return value && Number.isInteger(id) && id > 0 ? id : null;
}

function pick<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
	return value !== null && (allowed as readonly string[]).includes(value) ? (value as T) : fallback;
}

export function readFilters(params: Pick<URLSearchParams, 'get'>): PlaybackFilters {
	return {
		q: params.get('q') ?? '',
		user: params.get('user') ?? '',
		kind: pick(params.get('kind'), kinds, 'all'),
		span: pick(params.get('days'), spans, 'all'),
		title: titleId(params.get('title'))
	};
}

/** The query string for the address; the defaults stay out of it. */
export function filterSearch(filters: PlaybackFilters): string {
	const params = new URLSearchParams();
	if (filters.q.trim()) params.set('q', filters.q.trim());
	if (filters.user) params.set('user', filters.user);
	if (filters.kind !== 'all') params.set('kind', filters.kind);
	if (filters.span !== 'all') params.set('days', filters.span);
	if (filters.title !== null) params.set('title', String(filters.title));
	const text = params.toString();
	return text ? `?${text}` : '';
}

export function isFiltered(filters: PlaybackFilters): boolean {
	return (
		filters.q.trim() !== '' ||
		filters.user !== '' ||
		filters.kind !== 'all' ||
		filters.span !== 'all' ||
		filters.title !== null
	);
}

const DAY = 86_400_000;

/** What the API is asked for. */
export function toQuery(
	filters: PlaybackFilters,
	limit: number,
	offset = 0,
	now: Date = new Date()
): PlaybackQuery {
	const query: PlaybackQuery = { q: filters.q, limit, offset };
	if (filters.user) query.users = [filters.user];
	if (filters.kind !== 'all') query.kind = filters.kind;
	if (filters.title !== null) query.titleId = filters.title;
	if (filters.span !== 'all') {
		query.since = new Date(now.getTime() - Number(filters.span) * DAY).toISOString();
	}
	return query;
}
