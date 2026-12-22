import { apiRequest } from './client.ts';

/**
 * Films and series as Filmarr's sync holds them (backend/src/filmarr/api/v1/titles.py and
 * _titles.py, docs/abgleich.md "Lesen: API und Abfragen"). Everything here reads Filmarr's own
 * rows, never a service, except the episodes of a series.
 */

export type TitleKind = 'movie' | 'series';

/** Where a title stands in one word (docs/datenmodell.md). */
export const titleStatuses = [
	'requested',
	'declined',
	'approved',
	'wanted',
	'unmonitored',
	'upcoming',
	'downloading',
	'importing',
	'imported',
	'partial',
	'available',
	'complete',
	'removed'
] as const;
export type TitleStatus = (typeof titleStatuses)[number];

/** Why a title is stuck. */
export const problems = [
	'request_failed',
	'import_blocked',
	'queue_warning',
	'download_failed',
	'stalled'
] as const;
export type Problem = (typeof problems)[number];

/** The steps of the track, in this order. */
export const trackStages = [
	'requested',
	'approved',
	'found',
	'downloading',
	'imported',
	'available',
	'subtitles'
] as const;
export type TrackStage = (typeof trackStages)[number];

export type StepState = 'done' | 'current' | 'pending' | 'skipped' | 'failed';

export interface EpisodeCount {
	/** Episodes whose file is there. */
	files: number;
	/** Episodes that count: aired and monitored, or with a file. */
	episodes: number;
}

export interface Title {
	id: number;
	kind: TitleKind;
	name: string;
	original_name: string | null;
	year: number | null;
	tmdb_id: number | null;
	tvdb_id: number | null;
	imdb_id: string | null;
	status: TitleStatus;
	stage: TrackStage | null;
	/** 0 to 1 while it loads. */
	progress: number | null;
	problem: Problem | null;
	/** The service's own words about the problem. */
	problem_detail: string | null;
	status_changed_at: string;
	/** Only for series. */
	episodes: EpisodeCount | null;
	jellyfin_url: string | null;
	/** The poster through Filmarr, always a picture (a placeholder where there is none). */
	poster: string;
}

export interface TitlePage {
	items: Title[];
	/** Titles that match, on all pages. */
	total: number;
	limit: number;
	offset: number;
}

export type TitleSort = 'name' | 'year' | 'added' | 'changed';

export interface TitleQuery {
	q?: string;
	kind?: TitleKind;
	status?: readonly TitleStatus[];
	/** `true`: only stuck titles. */
	problem?: boolean;
	sort?: TitleSort;
	descending?: boolean;
	limit?: number;
	offset?: number;
}

export interface Step {
	stage: TrackStage;
	state: StepState;
	/** When the step was reached, if Filmarr knows. */
	at: string | null;
	/** Series: episodes that went through this step. */
	done: number | null;
	/** Series: episodes that count. */
	total: number | null;
}

export interface Season {
	/** 0 holds the specials. */
	season_number: number;
	status: TitleStatus;
	monitored: boolean;
	/** Episodes that count. */
	episodes: number;
	/** Episodes whose file is there. */
	files: number;
	/** All episodes Sonarr knows, also future and unmonitored ones. */
	total: number;
	in_library: number;
	downloading: number;
	subtitles_missing: number;
	next_airing: string | null;
}

/** The title in Radarr (film) or Sonarr (series). */
export interface Instance {
	connection_id: number;
	service_id: number;
	monitored: boolean;
	status: string | null;
	quality_profile: string | null;
	has_file: boolean;
	quality: string | null;
	size_bytes: number;
	/** Series: its name in the addresses of Sonarr's web UI. */
	slug: string | null;
	released_at: string | null;
	added_at: string | null;
	file_added_at: string | null;
	synced_at: string;
}

export type RequestStatus = 'pending' | 'approved' | 'declined' | 'failed' | 'completed';

/** A request in Seerr. */
export interface TitleRequest {
	id: number;
	connection_id: number;
	/** Its number in Seerr. */
	service_id: number;
	status: RequestStatus;
	media_status: string | null;
	is_4k: boolean;
	/** Series: the seasons asked for. */
	seasons: number[];
	requested_by: string | null;
	decided_by: string | null;
	/** Seerr asked by itself (a watchlist). */
	is_auto_request: boolean;
	requested_at: string;
	changed_at: string;
}

export interface EpisodeRef {
	season_number: number;
	episode_number: number;
}

/** The download as SABnzbd or qBittorrent see it. */
export interface ClientDownload {
	connection_id: number;
	name: string;
	category: string;
	/** `queued`, `downloading`, `paused`, `stalled`, `processing`, `completed`, `seeding`, ... */
	state: string;
	client_state: string;
	/** SABnzbd after loading: `verifying`, `repairing`, `extracting`, ... */
	stage: string | null;
	progress: number;
	size_bytes: number | null;
	remaining_bytes: number | null;
	/** Bytes per second. */
	speed: number | null;
	eta_seconds: number | null;
	error: string | null;
	added_at: string | null;
	completed_at: string | null;
}

/** One download in the queue of Radarr or Sonarr; a season pack is one. */
export interface QueueDownload {
	key: string;
	connection_id: number;
	/** `null`: Radarr or Sonarr hold the release back (delay profile). */
	download_id: string | null;
	release: string;
	status: string;
	/** `downloading`, `importPending`, `importing`, `importBlocked`, `imported`, `failed`, ... */
	tracked_state: string | null;
	/** `ok`, `warning`, `error`. */
	tracked_status: string | null;
	messages: string[];
	error: string | null;
	protocol: string | null;
	download_client: string | null;
	indexer: string | null;
	quality: string | null;
	size_bytes: number;
	size_left_bytes: number;
	progress: number;
	estimated_completion: string | null;
	added_at: string | null;
	episodes: EpisodeRef[];
	client: ClientDownload | null;
}

/** What Bazarr misses. */
export interface Subtitles {
	missing: string[];
	episodes_missing: number;
	seasons: Record<string, number>;
}

/** Something that happened to a title. */
export interface HistoryEntry {
	id: number;
	occurred_at: string;
	event_type: string;
	/** German, ready to show; the page builds its own sentence from `data`. */
	message: string | null;
	data: Record<string, unknown>;
	connection_id: number | null;
	title_id: number | null;
	title: Title | null;
}

export interface TitleDetail extends Title {
	steps: Step[];
	seasons: Season[];
	instances: Instance[];
	/** Newest first. */
	requests: TitleRequest[];
	queue: QueueDownload[];
	/** `null`: no Bazarr connected, or it misses nothing. */
	subtitles: Subtitles | null;
	/** Newest first. */
	timeline: HistoryEntry[];
}

export interface Episode {
	season_number: number;
	episode_number: number;
	name: string | null;
	air_date: string | null;
	aired_at: string | null;
	monitored: boolean;
	has_file: boolean;
	/** In the queue of Sonarr right now. */
	downloading: boolean;
}

export type PosterSize = 'small' | 'medium' | 'large';

/** The address of a title's poster; the browser asks only Filmarr. */
export function posterUrl(title: Pick<Title, 'poster'>, size: PosterSize = 'medium'): string {
	return `${title.poster}?size=${size}`;
}

/** The query string of a list of titles, without empty values. */
export function titleSearch(query: TitleQuery): string {
	const params = new URLSearchParams();
	if (query.q?.trim()) params.set('q', query.q.trim());
	if (query.kind) params.set('kind', query.kind);
	for (const status of query.status ?? []) params.append('status', status);
	if (query.problem !== undefined) params.set('problem', String(query.problem));
	if (query.sort) params.set('sort', query.sort);
	if (query.descending) params.set('descending', 'true');
	if (query.limit !== undefined) params.set('limit', String(query.limit));
	if (query.offset) params.set('offset', String(query.offset));
	const text = params.toString();
	return text ? `?${text}` : '';
}

export function listTitles(query: TitleQuery = {}): Promise<TitlePage> {
	return apiRequest<TitlePage>(`/titles${titleSearch(query)}`);
}

export function getTitle(id: number): Promise<TitleDetail> {
	return apiRequest<TitleDetail>(`/titles/${id}`);
}

/** Asked from Sonarr right now. 409: no Sonarr connection, 502: Sonarr did not answer. */
export function listEpisodes(id: number, season?: number): Promise<Episode[]> {
	const query = season === undefined ? '' : `?season=${season}`;
	return apiRequest<Episode[]>(`/titles/${id}/episodes${query}`);
}

/** Look at this title in every service now; the job runs a few seconds later. */
export function syncTitle(id: number): Promise<{ job_id: number }> {
	return apiRequest<{ job_id: number }>(`/titles/${id}/sync`, { method: 'POST' });
}
