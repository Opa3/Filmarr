/**
 * The page "Kalender" (docs/kalender.md): which month it shows and how, the days of the month
 * grid, on which day an entry falls, and how an entry names its state.
 */
import type { CalendarEntry, EntryState, ReleaseKind } from '#lib/api/calendar.ts';
import type { TitleKind } from '#lib/api/titles.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import { episodeRange, problemLabel, problemTone, type Badge } from '#lib/titles/status.ts';

export const views = ['month', 'list'] as const;
export type View = (typeof views)[number];

export interface CalendarFilters {
	view: View;
	kind: TitleKind | 'all';
	/** `YYYY-MM`. */
	month: string;
}

function pad(value: number): string {
	return String(value).padStart(2, '0');
}

/** `YYYY-MM-DD` of a day in the browser's time zone. */
export function dayKey(date: Date): string {
	return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** `YYYY-MM` of the month a day lies in, in the browser's time zone. */
export function monthOf(date: Date): string {
	return `${date.getFullYear()}-${pad(date.getMonth() + 1)}`;
}

function parseMonth(month: string): [number, number] {
	const [year, number] = month.split('-').map(Number);
	return [year, number - 1];
}

/** The month `by` months before (negative) or after `month`. */
export function shiftMonth(month: string, by: number): string {
	const [year, index] = parseMonth(month);
	return monthOf(new Date(year, index + by, 1));
}

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;

export function readFilters(
	params: Pick<URLSearchParams, 'get'>,
	today = new Date()
): CalendarFilters {
	const view = params.get('view');
	const kind = params.get('kind');
	const month = params.get('month');
	return {
		view: view === 'list' ? 'list' : 'month',
		kind: kind === 'movie' || kind === 'series' ? kind : 'all',
		month: month && MONTH.test(month) ? month : monthOf(today)
	};
}

/** The query string for the address; the defaults (month view, everything, this month) stay out. */
export function filterSearch(filters: CalendarFilters, today = new Date()): string {
	const params = new URLSearchParams();
	if (filters.view !== 'month') params.set('view', filters.view);
	if (filters.kind !== 'all') params.set('kind', filters.kind);
	if (filters.month !== monthOf(today)) params.set('month', filters.month);
	const text = params.toString();
	return text ? `?${text}` : '';
}

export interface Day {
	key: string;
	date: Date;
	/** Belongs to the month shown (the grid starts and ends with days of the months around). */
	inMonth: boolean;
	today: boolean;
}

/** The weeks of the month grid, Monday first, from the week of the 1st to that of the last day. */
export function monthGrid(month: string, today = new Date()): Day[][] {
	const [year, index] = parseMonth(month);
	const first = new Date(year, index, 1);
	const last = new Date(year, index + 1, 0);
	// Monday is 0: getDay() counts from Sunday.
	const lead = (first.getDay() + 6) % 7;
	const trail = 6 - ((last.getDay() + 6) % 7);
	const count = lead + last.getDate() + trail;
	const todayKey = dayKey(today);
	const weeks: Day[][] = [];
	for (let offset = 0; offset < count; offset += 1) {
		const date = new Date(year, index, 1 - lead + offset);
		const key = dayKey(date);
		if (offset % 7 === 0) weeks.push([]);
		weeks[weeks.length - 1].push({
			key,
			date,
			inMonth: date.getMonth() === index,
			today: key === todayKey
		});
	}
	return weeks;
}

/** What the page asks the API for: from the first day of the grid up to the day after its last. */
export function gridRange(month: string): { start: Date; end: Date } {
	const weeks = monthGrid(month);
	const first = weeks[0][0].date;
	const last = weeks[weeks.length - 1][6].date;
	return {
		start: new Date(first.getFullYear(), first.getMonth(), first.getDate()),
		end: new Date(last.getFullYear(), last.getMonth(), last.getDate() + 1)
	};
}

/**
 * The day an entry falls on: films on the day of their release as Radarr names it, episodes on
 * the day they air in the browser's time zone (as Sonarr's own calendar does).
 */
export function entryDay(entry: Pick<CalendarEntry, 'date' | 'airs_at'>): string {
	if (entry.date) return entry.date;
	return dayKey(new Date(entry.airs_at ?? 0));
}

/** The entries by day, in the order they came (the API sends them earliest first). */
export function byDay(entries: readonly CalendarEntry[]): Map<string, CalendarEntry[]> {
	const days = new Map<string, CalendarEntry[]>();
	for (const entry of entries) {
		const key = entryDay(entry);
		const list = days.get(key);
		if (list) list.push(entry);
		else days.set(key, [entry]);
	}
	return days;
}

export const stateLabel: Record<EntryState, MessageKey> = {
	upcoming: 'calendar.state.upcoming',
	cinema: 'calendar.state.cinema',
	missing: 'calendar.state.missing',
	loading: 'calendar.state.loading',
	there: 'calendar.state.there'
};

/** Missing waits on someone (a search, a person); loading is a service at work. */
export const stateTone: Record<EntryState, Tone> = {
	upcoming: 'muted',
	cinema: 'muted',
	missing: 'warn',
	loading: 'busy',
	there: 'ok'
};

/** The one tag of an entry: why its download is stuck, if it is, else its state. */
export function entryBadge(entry: Pick<CalendarEntry, 'state' | 'problem'>): Badge {
	if (entry.state === 'loading' && entry.problem) {
		return { label: problemLabel[entry.problem], tone: problemTone[entry.problem] };
	}
	return { label: stateLabel[entry.state], tone: stateTone[entry.state] };
}

export const releaseLabel: Record<ReleaseKind, MessageKey> = {
	cinema: 'calendar.release.cinema',
	digital: 'calendar.release.digital',
	physical: 'calendar.release.physical'
};

/** `S05E01`, or `S02E05–E10` for several. */
export function episodesCode(entry: Pick<CalendarEntry, 'episodes'>): string {
	return episodeRange(
		entry.episodes.map((episode) => ({
			season_number: episode.season,
			episode_number: episode.number
		}))
	);
}

/** Episodes of an entry that are there already, when only some are. */
export function partlyThere(entry: Pick<CalendarEntry, 'episodes' | 'state'>): number | null {
	if (entry.episodes.length < 2 || entry.state === 'there') return null;
	const there = entry.episodes.filter((episode) => episode.state === 'there').length;
	return there > 0 ? there : null;
}

/** Monday to Sunday, short, in the language of the page. */
export function weekdayNames(locale: string): string[] {
	const format = new Intl.DateTimeFormat(locale, { weekday: 'short' });
	// 2024-01-01 was a Monday.
	return Array.from({ length: 7 }, (_, day) => format.format(new Date(2024, 0, 1 + day)));
}

/** "Dezember 2026". */
export function monthTitle(month: string, locale: string): string {
	const [year, index] = parseMonth(month);
	return new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' }).format(
		new Date(year, index, 15)
	);
}

/** "Mittwoch, 3. Dezember". */
export function dayTitle(key: string, locale: string): string {
	const [year, month, day] = key.split('-').map(Number);
	return new Intl.DateTimeFormat(locale, { weekday: 'long', day: 'numeric', month: 'long' }).format(
		new Date(year, month - 1, day)
	);
}

/** "20:00" for episodes; films have no time. */
export function airTime(entry: Pick<CalendarEntry, 'airs_at'>, locale: string): string | null {
	if (!entry.airs_at) return null;
	return new Intl.DateTimeFormat(locale, { hour: '2-digit', minute: '2-digit' }).format(
		new Date(entry.airs_at)
	);
}
