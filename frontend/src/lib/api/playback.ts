/**
 * Who watches what in Jellyfin, and when (FP-25): backend/src/filmarr/api/v1/playback.py,
 * docs/wiedergaben.md.
 */
import { apiRequest } from './client.ts';
import type { Title } from './titles.ts';

export type PlaybackEnd = 'stopped' | 'gone' | 'unknown';

export interface Playback {
	id: number;
	/** The account in Jellyfin. */
	user_id: string;
	user_name: string;
	item_kind: 'movie' | 'episode';
	/** The film, or the name of the episode. */
	name: string;
	year: number | null;
	series_name: string | null;
	season_number: number | null;
	episode_number: number | null;
	episode_number_end: number | null;
	device: string | null;
	/** The app. */
	client: string | null;
	/** `DirectPlay`, `Remux`, `DirectStream` or `Transcode`. */
	method: string | null;
	started_at: string;
	/** `false`: Filmarr saw it first while it ran, or knows it only from the last state. */
	start_known: boolean;
	/** `null`: it runs now. */
	ended_at: string | null;
	end: PlaybackEnd | null;
	last_seen_at: string;
	paused: boolean;
	position_seconds: number | null;
	runtime_seconds: number | null;
	/** 0 to 1. */
	progress: number | null;
	/** Watched to the end; `null`: not known. */
	completed: boolean | null;
	sources: string[];
	/** The film or the series in Filmarr. */
	title: Title | null;
}

export interface PlaybackPage {
	items: Playback[];
	total: number;
	limit: number;
	offset: number;
}

export interface PlaybackQuery {
	/** Accounts (their ids in Jellyfin). */
	users?: readonly string[];
	kind?: 'movie' | 'episode';
	titleId?: number;
	/** Started at or after (ISO). */
	since?: string;
	until?: string;
	q?: string;
	running?: boolean;
	limit?: number;
	offset?: number;
}

export function playbackSearch(query: PlaybackQuery): string {
	const params = new URLSearchParams();
	for (const user of query.users ?? []) params.append('user', user);
	if (query.kind) params.set('kind', query.kind);
	if (query.titleId !== undefined) params.set('title_id', String(query.titleId));
	if (query.since) params.set('since', query.since);
	if (query.until) params.set('until', query.until);
	if (query.q?.trim()) params.set('q', query.q.trim());
	if (query.running !== undefined) params.set('running', String(query.running));
	if (query.limit !== undefined) params.set('limit', String(query.limit));
	if (query.offset) params.set('offset', String(query.offset));
	const text = params.toString();
	return text ? `?${text}` : '';
}

/** The playbacks, the latest start first. */
export function listPlaybacks(query: PlaybackQuery = {}): Promise<PlaybackPage> {
	return apiRequest<PlaybackPage>(`/playback${playbackSearch(query)}`);
}

/** What runs now, the latest start first. */
export function nowPlaying(): Promise<Playback[]> {
	return apiRequest<Playback[]>('/playback/now');
}

export interface Person {
	user_id: string;
	name: string;
	is_admin: boolean;
	is_disabled: boolean;
	/** Jellyfin no longer lists the account. */
	gone: boolean;
	plays: number;
	/** Playbacks in the last 30 days. */
	recent_plays: number;
	last_played_at: string | null;
	/** Playbacks that run now. */
	watching: number;
}

/** The accounts of Jellyfin, the one that watched last first. */
export function listPeople(): Promise<Person[]> {
	return apiRequest<Person[]>('/playback/people');
}

export interface Watcher {
	user_id: string;
	name: string;
	plays: number;
	last_at: string | null;
	/** A film: watched to the end at least once. */
	completed: boolean;
	/** A series: episodes watched to the end. */
	episodes_played: number;
	last_season: number | null;
	last_episode: number | null;
	progress: number | null;
	watching: boolean;
}

/** Who watched a film or a series, the latest first. */
export function titleWatchers(titleId: number): Promise<Watcher[]> {
	return apiRequest<Watcher[]>(`/playback/titles/${titleId}`);
}
