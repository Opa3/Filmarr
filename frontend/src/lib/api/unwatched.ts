/**
 * "Nicht mehr angeschaut" (FP-25): films, series and seasons nobody has watched for a while,
 * with the room they take (backend/src/filmarr/api/v1/unwatched.py). Nothing is deleted here.
 */
import { apiRequest } from './client.ts';
import type { Title, TitleKind } from './titles.ts';

export type UnwatchedSort = 'size' | 'watched' | 'added';

export interface UnwatchedEntry {
	title: Title;
	/** Only per season; `null`: the whole film or series. */
	season_number: number | null;
	/** `null`: not known yet. */
	size_bytes: number | null;
	/** Episodes with a file, of the series or the season. */
	episodes: number | null;
	added_at: string | null;
	watched: boolean;
	/** `null` with `watched`: Jellyfin did not say when. */
	last_watched_at: string | null;
	last_watched_by: string | null;
	requested_by: string[];
	/** Radarr or Sonarr have no file of it. */
	only_in_jellyfin: boolean;
	/** `false` and not `watched`: Filmarr does not find it in Jellyfin, so nobody knows. */
	in_jellyfin: boolean;
}

export interface UnwatchedPage {
	items: UnwatchedEntry[];
	total: number;
	/** The room all matches take, not only this page. */
	total_size_bytes: number;
	/** Why what was watched may be missing: not written down, or not read for two days. */
	outdated: 'off' | 'stale' | null;
	watched_read_at: string | null;
	limit: number;
	offset: number;
}

export interface UnwatchedQuery {
	/** Not watched at or after this moment (ISO), or never. */
	notSince?: string;
	never?: boolean;
	/** Only this account's watching counts (its id in Jellyfin). */
	by?: string;
	kind?: TitleKind;
	addedBefore?: string;
	/** Bytes. */
	minSize?: number;
	requestedBy?: string;
	perSeason?: boolean;
	sort?: UnwatchedSort;
	descending?: boolean;
	limit?: number;
	offset?: number;
}

export function unwatchedSearch(query: UnwatchedQuery): string {
	const params = new URLSearchParams();
	if (query.notSince) params.set('not_since', query.notSince);
	if (query.never) params.set('never', 'true');
	if (query.by) params.set('by', query.by);
	if (query.kind) params.set('kind', query.kind);
	if (query.addedBefore) params.set('added_before', query.addedBefore);
	if (query.minSize) params.set('min_size', String(query.minSize));
	if (query.requestedBy) params.set('requested_by', query.requestedBy);
	if (query.perSeason) params.set('per_season', 'true');
	if (query.sort) params.set('sort', query.sort);
	if (query.descending !== undefined) params.set('descending', String(query.descending));
	if (query.limit !== undefined) params.set('limit', String(query.limit));
	if (query.offset) params.set('offset', String(query.offset));
	const text = params.toString();
	return text ? `?${text}` : '';
}

export function listUnwatched(query: UnwatchedQuery = {}): Promise<UnwatchedPage> {
	return apiRequest<UnwatchedPage>(`/playback/unwatched${unwatchedSearch(query)}`);
}

/** Everyone who asked for something in Seerr. */
export function listRequesters(): Promise<string[]> {
	return apiRequest<string[]>('/playback/unwatched/requesters');
}
