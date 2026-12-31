import { ApiError, apiRequest } from './client.ts';
import type { TitleKind } from './titles.ts';

/**
 * The statistics (backend/src/filmarr/api/v1/stats.py, docs/statistik.md): what Radarr and
 * Sonarr hold, what was loaded when, the requests in Seerr and what was watched in Jellyfin.
 */

export interface StockGroup {
	/** Quality of the files (films) or quality profile (series); `null`: unnamed. */
	name: string | null;
	titles: number;
	size_bytes: number;
}

export interface KindStock {
	kind: TitleKind;
	/** Films in Radarr or series in Sonarr. */
	titles: number;
	/** Films whose file is there, series with at least one episode file. */
	with_files: number;
	/** Series: episode files. Films: 0. */
	episode_files: number;
	size_bytes: number;
	/** Size of the disks with the root folders; `null`: not known (yet). */
	disk_bytes: number | null;
	/** Titles with files, the most first. */
	groups: StockGroup[];
}

export interface LibraryStats {
	kinds: KindStock[];
	/** The disks of films and series, one they share counted once. */
	disk_bytes: number | null;
}

export const statsPeriods = ['days', 'weeks', 'months'] as const;
/** 30 days, 12 weeks or 12 months, the current one included. */
export type StatsPeriod = (typeof statsPeriods)[number];

export const protocols = ['usenet', 'torrent', 'unknown'] as const;
export type Protocol = (typeof protocols)[number];

export interface Tally {
	count: number;
	size_bytes: number;
}

export interface DownloadBucket {
	/** First day of the day, week (Monday) or month, `YYYY-MM-DD`. */
	start: string;
	grabbed: Record<Protocol, Tally>;
	imported: number;
	failed: number;
}

export interface DownloadStats {
	period: StatsPeriod;
	zone: string;
	start: string;
	end: string;
	buckets: DownloadBucket[];
	grabbed: Record<Protocol, Tally>;
	imported: number;
	failed: number;
	/** The oldest download in Filmarr's history: the numbers count from there. */
	since: string | null;
}

export interface PersonRequests {
	/** As Seerr shows the person; `null`: Seerr named nobody. */
	name: string | null;
	requests: number;
	available: number;
	declined: number;
	/** From the request until it was in Jellyfin; `null`: no duration known. */
	median_seconds: number | null;
}

export interface RequestStats {
	period: StatsPeriod;
	zone: string;
	start: string;
	end: string;
	/** Made in the span. */
	requests: number;
	available: number;
	/** Waiting for a decision. */
	pending: number;
	/** Approved, not in Jellyfin yet. */
	underway: number;
	declined: number;
	/** Available requests with a known duration. */
	measured: number;
	median_seconds: number | null;
	slowest: { title_id: number; name: string; seconds: number } | null;
	/** Per band: under 1 hour, 6 hours, 1 day, 3 days, 7 days, and more. */
	spread: number[];
	/** Most requests first. */
	people: PersonRequests[];
	/** Durations are known from here (Filmarr's first sync). */
	since: string | null;
}

export interface WatchedTitle {
	title_id: number;
	name: string;
	year: number | null;
	plays: number;
	/** Accounts that watched it in the span, never their names. */
	people: number;
	last_at: string;
}

export interface UnwatchedTitle {
	title_id: number;
	kind: TitleKind;
	name: string;
	year: number | null;
	/** The earliest Filmarr knows it in Jellyfin. */
	there_since: string | null;
}

export interface WatchStats {
	period: StatsPeriod;
	zone: string;
	start: string;
	end: string;
	movie_plays: number;
	episode_plays: number;
	/** Accounts with a playback in the span. */
	accounts: number;
	/** Playbacks watched to the end. */
	completed: number;
	/** Most played first; an episode counts for its series. */
	movies: WatchedTitle[];
	series: WatchedTitle[];
	in_library: Record<TitleKind, number>;
	/** Not bound to the span: in Jellyfin and never watched by anybody. */
	never: Record<TitleKind, number>;
	/** Never watched, longest there first. */
	never_longest: UnwatchedTitle[];
	/** The oldest playback in Filmarr's history. */
	since: string | null;
	/** Why playbacks may be missing: not written down, or not read for two days. */
	outdated: 'off' | 'stale' | null;
	watched_read_at: string | null;
}

/** Watched seconds by what Jellyfin did with the file. */
export interface Methods {
	direct: number;
	/** Only the sound converted. */
	audio: number;
	/** The picture converted. */
	video: number;
}

export interface Viewer {
	/** The person, else the account; `null`: nobody said. */
	name: string | null;
	movie_seconds: number;
	episode_seconds: number;
	plays: number;
	last_at: string | null;
	/** Sent to their players, estimated. */
	bytes: number;
	/** Of it, outside the home network. */
	remote_bytes: number;
	methods: Methods;
	/** Why Jellyfin converted most often, in its words. */
	reason: string | null;
}

export interface ViewingDevice {
	name: string | null;
	device: string | null;
	client: string | null;
	methods: Methods;
	reason: string | null;
}

export interface PersonRoom {
	name: string | null;
	titles: number;
	size_bytes: number;
	unwatched_titles: number;
	unwatched_bytes: number;
}

export interface PeopleStats {
	period: StatsPeriod;
	zone: string;
	start: string;
	end: string;
	viewers: Viewer[];
	/** Only those Jellyfin converted something for. */
	devices: ViewingDevice[];
	methods: Methods;
	reason: string | null;
	bytes: number;
	remote_bytes: number;
	/** Sent data and how it was sent are known from here; `null`: not yet. */
	measured_since: string | null;
	/** What each asked for and is on the disk; not bound to the span. */
	room: PersonRoom[];
	outdated: 'off' | 'stale' | null;
	watched_read_at: string | null;
}

export interface Amount {
	downloaded: number;
	uploaded: number;
}

export interface NamedAmount extends Amount {
	/** Empty: not known. */
	name: string;
}

export interface TrafficBucket extends Amount {
	start: string;
}

export interface TrafficStats extends Amount {
	period: StatsPeriod;
	zone: string;
	start: string;
	end: string;
	buckets: TrafficBucket[];
	categories: NamedAmount[];
	indexers: NamedAmount[];
	/** Counted from here; `null`: not yet. */
	since: string | null;
}

export interface IndexerQuality {
	/** Empty: not known. */
	name: string;
	downloads: number;
	succeeded: number;
	failed: number;
	median_seconds: number | null;
	uploaded: number;
}

export interface IndexerStats {
	period: StatsPeriod;
	zone: string;
	indexers: IndexerQuality[];
}

export interface StorageStats {
	period: StatsPeriod;
	zone: string;
	buckets: { start: string; used_bytes: number | null }[];
	total_bytes: number | null;
	used_bytes: number | null;
	/** What films and series take themselves. */
	library_bytes: number | null;
	/** `null`: less than three days of readings. */
	growth_per_week: number | null;
	/** `null`: not growing, or not known. */
	days_to_full: number | null;
	since: string | null;
}

export function getLibraryStats(): Promise<LibraryStats> {
	return apiRequest<LibraryStats>('/stats/library');
}

export function getDownloadStats(period: StatsPeriod, zone: string): Promise<DownloadStats> {
	const params = new URLSearchParams({ period, tz: zone });
	return apiRequest<DownloadStats>(`/stats/downloads?${params.toString()}`);
}

export function getRequestStats(period: StatsPeriod, zone: string): Promise<RequestStats> {
	const params = new URLSearchParams({ period, tz: zone });
	return apiRequest<RequestStats>(`/stats/requests?${params.toString()}`);
}

export function getWatchStats(period: StatsPeriod, zone: string): Promise<WatchStats> {
	const params = new URLSearchParams({ period, tz: zone });
	return apiRequest<WatchStats>(`/stats/watching?${params.toString()}`);
}

function periodQuery(period: StatsPeriod, zone: string): string {
	return new URLSearchParams({ period, tz: zone }).toString();
}

export function getPeopleStats(period: StatsPeriod, zone: string): Promise<PeopleStats> {
	return apiRequest<PeopleStats>(`/stats/people?${periodQuery(period, zone)}`);
}

export function getTrafficStats(period: StatsPeriod, zone: string): Promise<TrafficStats> {
	return apiRequest<TrafficStats>(`/stats/traffic?${periodQuery(period, zone)}`);
}

export function getIndexerStats(period: StatsPeriod, zone: string): Promise<IndexerStats> {
	return apiRequest<IndexerStats>(`/stats/indexers?${periodQuery(period, zone)}`);
}

export function getStorageStats(period: StatsPeriod, zone: string): Promise<StorageStats> {
	return apiRequest<StorageStats>(`/stats/storage?${periodQuery(period, zone)}`);
}

/**
 * `null` where the server does not let this login read the numbers (403): who requested and
 * watched what is not for everybody who may see the page.
 */
export async function unlessRefused<T>(numbers: Promise<T>): Promise<T | null> {
	try {
		return await numbers;
	} catch (error) {
		if (error instanceof ApiError && error.status === 403) return null;
		throw error;
	}
}
