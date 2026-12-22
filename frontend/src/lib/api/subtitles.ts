import { ApiError, apiRequest } from './client.ts';
import type { Title, TitleKind } from './titles.ts';

/**
 * Subtitles (backend/src/filmarr/api/v1/subtitles.py, docs/untertitel.md): what Bazarr misses,
 * its providers and queue, and the orders of the page. Films go by their ID in Radarr, series
 * by their ID in Sonarr and episodes by Sonarr's episode ID, as Bazarr knows them.
 */

export interface SeasonGap {
	season: number;
	/** Episodes of this season that miss a subtitle. */
	episodes: number;
}

export interface SubtitleGap {
	id: number;
	kind: TitleKind;
	/** The film in Radarr or the series in Sonarr: what the orders go by. */
	service_id: number;
	name: string;
	/** `null`: Filmarr has no title for what Bazarr reports. */
	title: Title | null;
	/** `de`, `en:forced`, `en:hi`. */
	missing: string[];
	episodes_missing: number;
	seasons: SeasonGap[];
	since: string;
	/** The open intervention "subtitles missing" of the title. */
	problem_id: number | null;
}

export interface BazarrConnection {
	id: number;
	name: string;
	link_url: string;
}

export interface GapPage {
	items: SubtitleGap[];
	total: number;
	limit: number;
	offset: number;
	movies: number;
	series: number;
	episodes: number;
	/** Every missing language and how many films and series miss it, most first. */
	languages: { language: string; titles: number }[];
	/** `null`: no active Bazarr connection. */
	bazarr: BazarrConnection | null;
}

export type GapSort = 'since' | 'name';

export interface GapQuery {
	kind?: TitleKind;
	language?: string;
	q?: string;
	sort?: GapSort;
	limit?: number;
	offset?: number;
}

export function gapSearch(query: GapQuery): string {
	const params = new URLSearchParams();
	if (query.kind) params.set('kind', query.kind);
	if (query.language) params.set('language', query.language);
	if (query.q?.trim()) params.set('q', query.q.trim());
	if (query.sort && query.sort !== 'since') params.set('sort', query.sort);
	if (query.limit !== undefined) params.set('limit', String(query.limit));
	if (query.offset) params.set('offset', String(query.offset));
	const text = params.toString();
	return text ? `?${text}` : '';
}

export function listGaps(query: GapQuery = {}): Promise<GapPage> {
	return apiRequest<GapPage>(`/subtitles${gapSearch(query)}`);
}

export interface TitleGap {
	/** `null`: the title misses nothing, or Bazarr does not look after it. */
	gap: SubtitleGap | null;
	bazarr: BazarrConnection | null;
}

/** What one title misses, for its page. */
export function getTitleGap(titleId: number): Promise<TitleGap> {
	return apiRequest<TitleGap>(`/subtitles/titles/${titleId}`);
}

export interface EpisodeGap {
	/** Sonarr's ID of the episode: what the orders go by. */
	episode_id: number;
	season: number;
	episode: number;
	title: string;
	missing: string[];
	/** The subtitles it has, embedded ones included. */
	present: string[];
}

/** The episodes of a series that miss subtitles, live from Bazarr. */
export function listEpisodeGaps(seriesId: number): Promise<EpisodeGap[]> {
	return apiRequest<EpisodeGap[]>(`/subtitles/series/${seriesId}/episodes`);
}

export interface Provider {
	name: string;
	ok: boolean;
	/** Bazarr's word for the block (`TooManyRequests`). */
	reason: string | null;
	/** When Bazarr asks it again, an estimate. */
	blocked_until: string | null;
}

export type BazarrJobState = 'pending' | 'running' | 'failed' | 'completed' | 'unknown';

export interface BazarrJob {
	id: number;
	/** In Bazarr's words. */
	name: string;
	state: BazarrJobState;
	updated_at: string | null;
	progress: number | null;
	message: string;
}

export interface BazarrState {
	/** Blocked ones first. */
	providers: Provider[];
	/** Running and waiting ones first. */
	jobs: BazarrJob[];
}

export function getBazarrState(): Promise<BazarrState> {
	return apiRequest<BazarrState>('/subtitles/bazarr');
}

/** Lift the blocks of all providers. Gives the ones that were blocked. */
export function resetProviders(): Promise<{ reset: string[] }> {
	return apiRequest<{ reset: string[] }>('/subtitles/providers/reset', { method: 'POST' });
}

export interface SubtitleSearch {
	kind: TitleKind;
	/** `radarr_id` or `sonarr_series_id`. */
	id: number;
	season?: number;
	episode?: number;
	episode_id?: number;
	/** Only this language, whether it is missing or not. */
	language?: string;
}

export interface EpisodeNumber {
	season: number;
	episode: number;
}

export interface Searched {
	name: string;
	title_id: number | null;
	/** Searched one by one; empty: the film or the whole series. */
	episodes: EpisodeNumber[];
	left_out: number;
	languages: string[];
}

/** Bazarr searches in the background; Filmarr looks again two minutes later. */
export function searchMissing(search: SubtitleSearch): Promise<Searched> {
	return apiRequest<Searched>('/subtitles/search', { method: 'POST', json: search });
}

/** What to find hits for: a film or an episode. */
export interface HitTarget {
	kind: 'movie' | 'episode';
	/** `radarr_id` or Sonarr's episode ID. */
	id: number;
}

export interface Candidate {
	/** To load it: valid for 30 minutes. */
	id: string;
	provider: string;
	language: string;
	/** How well it fits the file, 0 to 1. */
	score: number;
	forced: boolean;
	hearing_impaired: boolean;
	release_names: string[];
	uploader: string | null;
	matches: string[];
	misses: string[];
}

function targetPath(target: HitTarget): string {
	return target.kind === 'movie'
		? `/subtitles/movies/${target.id}`
		: `/subtitles/episodes/${target.id}`;
}

/** What the providers have; takes a while. */
export function findCandidates(target: HitTarget): Promise<Candidate[]> {
	return apiRequest<Candidate[]>(`${targetPath(target)}/candidates`);
}

export interface Picked {
	name: string;
	title_id: number | null;
	language: string;
	provider: string;
	episode: EpisodeNumber | null;
}

export function pickCandidate(target: HitTarget, candidateId: string): Promise<Picked> {
	return apiRequest<Picked>(`${targetPath(target)}/candidates/${encodeURIComponent(candidateId)}`, {
		method: 'POST'
	});
}

export const subtitleFailures = [
	'no_connection',
	'invalid',
	'expired',
	'gone',
	'nothing_missing',
	'refused',
	'csrf',
	'auth',
	'unreachable'
] as const;
export type SubtitleFailureCode = (typeof subtitleFailures)[number];

export interface SubtitleFailure {
	/** `null`: no answer, or one without a known code. */
	code: SubtitleFailureCode | null;
	/** Bazarr's own sentence. */
	reason: string | null;
}

export function subtitleFailureOf(error: unknown): SubtitleFailure {
	const none: SubtitleFailure = { code: null, reason: null };
	if (!(error instanceof ApiError)) return none;
	const detail = (error.detail as { detail?: unknown } | undefined)?.detail;
	if (typeof detail !== 'object' || detail === null) return none;
	const { code, reason } = detail as Record<string, unknown>;
	return {
		code: subtitleFailures.includes(code as SubtitleFailureCode)
			? (code as SubtitleFailureCode)
			: null,
		reason: typeof reason === 'string' ? reason : null
	};
}
