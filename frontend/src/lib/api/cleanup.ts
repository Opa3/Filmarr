/**
 * Cleanup suggestions (FP-21.1, backend/src/filmarr/api/v1/cleanup.py, docs/aufraeumen.md): what
 * could go to free room, and why. Deleting goes through `deletions.ts` (FP-14).
 */
import { apiRequest } from './client.ts';
import type { Title, TitleKind } from './titles.ts';

export const cleanupRules = ['never', 'long_ago', 'large'] as const;
/** Why: never watched, watched long ago, big and not watched for a while. */
export type CleanupRule = (typeof cleanupRules)[number];

export interface Suggestion {
	title: Title;
	/** A season of the series; `null`: the whole film or series. */
	season_number: number | null;
	rule: CleanupRule;
	/** What deleting frees; `null`: not known yet. */
	size_bytes: number | null;
	/** Episodes with a file, of the series or the season. */
	episodes: number | null;
	added_at: string | null;
	watched: boolean;
	/** `null` with `watched`: Jellyfin did not say when. */
	last_watched_at: string | null;
	last_watched_by: string | null;
	requested_by: string[];
	/** Radarr or Sonarr have no file of it: it can only be deleted in Jellyfin. */
	only_in_jellyfin: boolean;
	/** Passed over then, and nothing changed since. */
	dismissed_at: string | null;
}

/** The thresholds of the settings section `cleanup`. */
export interface CleanupRules {
	watched_months: number;
	never_months: number;
	large_bytes: number;
	large_months: number;
	seasons: boolean;
}

/** What the rules looked at (of the kind asked for), and why the rest stays. */
export interface CleanupChecked {
	/** Films and series with files. */
	titles: number;
	/** Watched within `watched_months`. */
	watched_lately: number;
	/** Never watched, but not there for `never_months` yet. */
	too_new: number;
	/** Not found in Jellyfin, so whether anybody watched them is unknown. */
	unknown: number;
}

export interface SuggestionPage {
	items: Suggestion[];
	total: number;
	/** What all matches take together, not only this page. */
	total_size_bytes: number;
	/** Why nothing is suggested: the playbacks are not written down, or what has been watched
	 * was not read for two days. */
	paused: 'off' | 'stale' | null;
	/** When Jellyfin's watched states were read last. */
	watched_read_at: string | null;
	/** Matches passed over; listed with `dismissed`. */
	dismissed: number;
	rules: CleanupRules;
	checked: CleanupChecked;
	limit: number;
	offset: number;
}

export interface SuggestionQuery {
	kind?: TitleKind;
	rule?: CleanupRule;
	/** Only those passed over, instead of the others. */
	dismissed?: boolean;
	limit?: number;
	offset?: number;
}

export function suggestionSearch(query: SuggestionQuery): string {
	const params = new URLSearchParams();
	if (query.kind) params.set('kind', query.kind);
	if (query.rule) params.set('rule', query.rule);
	if (query.dismissed) params.set('dismissed', 'true');
	if (query.limit !== undefined) params.set('limit', String(query.limit));
	if (query.offset) params.set('offset', String(query.offset));
	const search = params.toString();
	return search ? `?${search}` : '';
}

export function listSuggestions(query: SuggestionQuery = {}): Promise<SuggestionPage> {
	return apiRequest<SuggestionPage>(`/cleanup${suggestionSearch(query)}`);
}

interface SuggestionKey {
	title_id: number;
	season_number: number | null;
}

function key(item: Suggestion): SuggestionKey {
	return { title_id: item.title.id, season_number: item.season_number };
}

/** Pass a suggestion over: it stays away until its size or its watching change. */
export function dismissSuggestion(item: Suggestion): Promise<void> {
	return apiRequest<void>('/cleanup/dismiss', { method: 'POST', json: key(item) });
}

/** Suggest something passed over again. */
export function restoreSuggestion(item: Suggestion): Promise<void> {
	return apiRequest<void>('/cleanup/restore', { method: 'POST', json: key(item) });
}
