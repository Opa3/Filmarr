/**
 * Converting big files down with Tdarr (backend/src/filmarr/api/v1/transcoding.py,
 * docs/verkleinern.md): where it stands, the files, and the choices for a title. The settings
 * are the section `transcoding`.
 */
import { ApiError, apiRequest } from './client.ts';
import type { StatsPeriod } from './stats.ts';
import type { TitleKind } from './titles.ts';

/** Section "transcoding" (backend/src/filmarr/core/settings/sections/transcoding.py). */
export interface TranscodingSettings {
	enabled: boolean;
	automatic_new: boolean;
	automatic_existing: boolean;
	movies: boolean;
	series: boolean;
	/** Lines: 720 or 1080. */
	target_resolution: number;
	/** Also convert files at the target that take this many GB an hour (`large_gb_per_hour`). */
	large_files: boolean;
	large_gb_per_hour: number;
	video_codec: 'h264' | 'h265';
	audio: 'aac' | 'copy';
	container: 'keep' | 'mp4';
	quality: 'high' | 'medium' | 'small';
	keep_hdr: boolean;
	torrent_seed_hours: number;
	delete_torrent: boolean;
	pause_while_watching: boolean;
	stop_while_watching: boolean;
	window: boolean;
	/** `HH:MM` in the time zone of the server. */
	window_start: string;
	window_end: string;
	tdarr_cache: string;
	path_map: string;
}

export type TranscodeState =
	'waiting' | 'seeding' | 'running' | 'replacing' | 'done' | 'skipped' | 'failed';

export type TranscodeGroup = 'open' | 'done' | 'left';

/** One film or episode file to convert. */
export interface TranscodeItem {
	id: number;
	title_id: number | null;
	kind: TitleKind;
	name: string;
	/** Episodes: `S01E02`; empty for films. */
	label: string;
	state: TranscodeState;
	/** A code for why it waits, was left or failed. */
	reason: string | null;
	/** A service's own words. */
	detail: string | null;
	size_bytes: number;
	size_after: number | null;
	width: number;
	height: number;
	/** 0 to 100 while converting. */
	progress: number | null;
	eta: string | null;
	encoder: string | null;
	seed_until: string | null;
	requested: boolean;
	finished_at: string | null;
	excluded: boolean;
}

export interface TranscodingOverview {
	enabled: boolean;
	/** A Tdarr connection is set up and on. */
	tdarr: boolean;
	automatic_new: boolean;
	automatic_existing: boolean;
	target_resolution: number;
	/** Files at the target are converted too from this many GB an hour; 0: none. */
	large_gb_per_hour: number;
	/** Why nothing is converted right now; `null`: something runs, or nothing was checked yet. */
	waiting: string | null;
	detail: string | null;
	checked_at: string | null;
	discovered_at: string | null;
	active: TranscodeItem[];
	/** By state, without the excluded titles. */
	counts: Partial<Record<TranscodeState, number>>;
	excluded: number;
	open_bytes: number;
	saved_bytes: number;
}

export interface TranscodingPage {
	items: TranscodeItem[];
	total: number;
	page: number;
	page_size: number;
}

export interface TranscodingTitle {
	enabled: boolean;
	excluded: boolean;
	items: TranscodeItem[];
}

export function getTranscoding(): Promise<TranscodingOverview> {
	return apiRequest<TranscodingOverview>('/transcoding');
}

export function listTranscodeItems(
	group: TranscodeGroup,
	page = 1,
	pageSize = 50
): Promise<TranscodingPage> {
	const query = new URLSearchParams({
		group,
		page: String(page),
		page_size: String(pageSize)
	});
	return apiRequest<TranscodingPage>(`/transcoding/items?${query}`);
}

/** Read the files of Radarr and Sonarr again now. */
export function scanTranscoding(): Promise<void> {
	return apiRequest<void>('/transcoding/scan', { method: 'POST' });
}

/** Convert this file as soon as nobody watches. */
export function convertItem(id: number): Promise<void> {
	return apiRequest<void>(`/transcoding/items/${id}/convert`, { method: 'POST' });
}

export function getTranscodingTitle(titleId: number): Promise<TranscodingTitle> {
	return apiRequest<TranscodingTitle>(`/transcoding/titles/${titleId}`);
}

/** Convert every file of the title above the target; ends an exclusion. */
export function convertTitle(titleId: number): Promise<TranscodingTitle> {
	return apiRequest<TranscodingTitle>(`/transcoding/titles/${titleId}/convert`, {
		method: 'POST'
	});
}

export function excludeTitle(titleId: number): Promise<TranscodingTitle> {
	return apiRequest<TranscodingTitle>(`/transcoding/titles/${titleId}/exclusion`, {
		method: 'PUT'
	});
}

export function includeTitle(titleId: number): Promise<TranscodingTitle> {
	return apiRequest<TranscodingTitle>(`/transcoding/titles/${titleId}/exclusion`, {
		method: 'DELETE'
	});
}

/** Why a call was refused: `disabled` (converting is off), `unreachable` (a service). */
export type TranscodingCode = 'disabled' | 'unreachable';

export function transcodingCode(error: unknown): TranscodingCode | null {
	if (!(error instanceof ApiError)) return null;
	return error.code === 'disabled' || error.code === 'unreachable' ? error.code : null;
}

/** Converted films or episodes together. */
export interface SavedTally {
	files: number;
	before_bytes: number;
	after_bytes: number;
	/** Converting time of the `timed` files it is known for. */
	seconds: number;
	timed: number;
}

export interface SavedFile {
	title_id: number | null;
	kind: TitleKind;
	name: string;
	label: string;
	before_bytes: number;
	after_bytes: number;
}

/** `GET /transcoding/stats`: how much room converting has gained. */
export interface SavingsStats {
	period: StatsPeriod;
	zone: string;
	films: SavedTally;
	episodes: SavedTally;
	/** Bytes saved on films before the first bucket, for a running total. */
	earlier_films: number;
	earlier_episodes: number;
	/** Per day, week (Monday) or month, oldest first; `films` and `episodes` in saved bytes. */
	buckets: { start: string; files: number; films: number; episodes: number }[];
	/** The files that gained the most. */
	largest: SavedFile[];
	/** Playing time over converting time. */
	speed: number | null;
	gpu_files: number;
	cpu_files: number;
	open_files: number;
	open_bytes: number;
	/** What the open files may gain if they shrink like the others did. */
	expected_bytes: number | null;
	since: string | null;
}

export function getSavingsStats(period: StatsPeriod, zone: string): Promise<SavingsStats> {
	const params = new URLSearchParams({ period, tz: zone });
	return apiRequest<SavingsStats>(`/transcoding/stats?${params}`);
}
