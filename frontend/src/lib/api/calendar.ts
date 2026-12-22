import { apiRequest } from './client.ts';
import type { Problem, TitleKind, TitleStatus } from './titles.ts';

/**
 * The calendar (backend/src/filmarr/api/v1/calendar.py, docs/kalender.md): what Radarr and
 * Sonarr expect in a period, and where each entry stands in Filmarr's eyes.
 */

/** `upcoming` not out yet, `cinema` in cinemas, `missing` out and not there, `loading`, `there`. */
export const entryStates = ['upcoming', 'cinema', 'missing', 'loading', 'there'] as const;
export type EntryState = (typeof entryStates)[number];

/** Which release of a film an entry is. */
export type ReleaseKind = 'cinema' | 'digital' | 'physical';

export interface CalendarEpisode {
	season: number;
	number: number;
	name: string | null;
	state: EntryState;
}

export interface CalendarEntry {
	/** The same for the same entry across calls. */
	key: string;
	kind: TitleKind;
	/** Films: the day of the release, `YYYY-MM-DD`. */
	date: string | null;
	/** Episodes: when they air; the page puts them on the day of the browser's time zone. */
	airs_at: string | null;
	release: ReleaseKind | null;
	name: string;
	year: number | null;
	tmdb_id: number | null;
	tvdb_id: number | null;
	imdb_id: string | null;
	/** The title in Filmarr, if the sync knows it. */
	title_id: number | null;
	title_status: TitleStatus | null;
	season: number | null;
	/** Series: the episodes airing at this moment, mostly one. */
	episodes: CalendarEpisode[];
	state: EntryState;
	/** 0 to 1 while it loads. */
	progress: number | null;
	/** While it loads: why the download is stuck. */
	problem: Problem | null;
	jellyfin_url: string | null;
	/** Address of the poster in Filmarr, for titles the sync knows. */
	poster: string | null;
}

export interface CalendarService {
	kind: 'radarr' | 'sonarr';
	/** `false`: no active connection of this kind. */
	connected: boolean;
	error: string | null;
	asked_at: string | null;
}

export interface Calendar {
	start: string;
	end: string;
	entries: CalendarEntry[];
	services: CalendarService[];
}

export interface CalendarQuery {
	start: Date;
	/** Not included. */
	end: Date;
	kind?: TitleKind;
}

export function calendarSearch(query: CalendarQuery): string {
	const params = new URLSearchParams({
		start: query.start.toISOString(),
		end: query.end.toISOString()
	});
	if (query.kind) params.set('kind', query.kind);
	return `?${params.toString()}`;
}

export function getCalendar(query: CalendarQuery): Promise<Calendar> {
	return apiRequest<Calendar>(`/calendar${calendarSearch(query)}`);
}
