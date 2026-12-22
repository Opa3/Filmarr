import type { CalendarEntry } from '#lib/api/calendar.ts';
import { calendarSearch } from '#lib/api/calendar.ts';
import { describe, expect, it } from 'vitest';
import {
	byDay,
	dayKey,
	entryBadge,
	entryDay,
	episodesCode,
	filterSearch,
	gridRange,
	monthGrid,
	partlyThere,
	readFilters,
	shiftMonth,
	weekdayNames
} from './calendar.ts';

const TODAY = new Date(2026, 11, 10, 15, 0);

function entry(fields: Partial<CalendarEntry>): CalendarEntry {
	return {
		key: 'movie:1:digital',
		kind: 'movie',
		date: '2026-12-07',
		airs_at: null,
		release: 'digital',
		name: 'Dune: Part Two',
		year: 2024,
		tmdb_id: 693134,
		tvdb_id: null,
		imdb_id: null,
		title_id: 3,
		title_status: 'downloading',
		season: null,
		episodes: [],
		state: 'loading',
		progress: 0.42,
		problem: null,
		jellyfin_url: null,
		poster: '/api/v1/titles/3/poster',
		...fields
	};
}

describe('the filters in the address', () => {
	it('read the month view of this month for everything when nothing is set', () => {
		expect(readFilters(new URLSearchParams(), TODAY)).toEqual({
			view: 'month',
			kind: 'all',
			month: '2026-12'
		});
	});

	it('take what the address says and ignore what it cannot be', () => {
		expect(readFilters(new URLSearchParams('view=list&kind=series&month=2027-01'), TODAY)).toEqual({
			view: 'list',
			kind: 'series',
			month: '2027-01'
		});
		expect(readFilters(new URLSearchParams('view=x&kind=y&month=2027-13'), TODAY)).toEqual({
			view: 'month',
			kind: 'all',
			month: '2026-12'
		});
	});

	it('leave the defaults out of the address', () => {
		expect(filterSearch({ view: 'month', kind: 'all', month: '2026-12' }, TODAY)).toBe('');
		expect(filterSearch({ view: 'list', kind: 'movie', month: '2027-01' }, TODAY)).toBe(
			'?view=list&kind=movie&month=2027-01'
		);
	});
});

describe('months', () => {
	it('go back and forth across the turn of the year', () => {
		expect(shiftMonth('2026-12', 1)).toBe('2027-01');
		expect(shiftMonth('2027-01', -1)).toBe('2026-12');
		expect(shiftMonth('2026-03', -14)).toBe('2025-01');
	});

	it('are whole weeks from Monday to Sunday', () => {
		const weeks = monthGrid('2026-12', TODAY);

		// December 2026 starts on a Tuesday and ends on a Thursday.
		expect(weeks).toHaveLength(5);
		expect(weeks.every((week) => week.length === 7)).toBe(true);
		expect(weeks[0][0].key).toBe('2026-11-30');
		expect(weeks[0][0].inMonth).toBe(false);
		expect(weeks[0][1].key).toBe('2026-12-01');
		expect(weeks[4][6].key).toBe('2027-01-03');
		expect(
			weeks
				.flat()
				.filter((day) => day.today)
				.map((day) => day.key)
		).toEqual(['2026-12-10']);
	});

	it('ask the API from the first day of the grid to the day after its last', () => {
		const { start, end } = gridRange('2026-12');

		expect(dayKey(start)).toBe('2026-11-30');
		expect(start.getHours()).toBe(0);
		expect(dayKey(end)).toBe('2027-01-04');
		expect(calendarSearch({ start, end, kind: 'movie' })).toBe(
			`?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}&kind=movie`
		);
	});

	it('name the weekdays from Monday on', () => {
		expect(weekdayNames('de')).toEqual(['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']);
	});
});

describe('entries', () => {
	it('fall on the day of their release, episodes on the local day they air', () => {
		const film = entry({});
		const local = new Date(2026, 11, 15, 21, 0);
		const episode = entry({ key: 'e', date: null, airs_at: local.toISOString() });

		expect(entryDay(film)).toBe('2026-12-07');
		expect(entryDay(episode)).toBe('2026-12-15');
		expect([...byDay([film, episode]).keys()]).toEqual(['2026-12-07', '2026-12-15']);
	});

	it('show why a download is stuck instead of "loading"', () => {
		expect(entryBadge(entry({}))).toEqual({ label: 'calendar.state.loading', tone: 'busy' });
		expect(entryBadge(entry({ problem: 'import_blocked' }))).toEqual({
			label: 'titles.problem.import_blocked',
			tone: 'warn'
		});
		expect(entryBadge(entry({ state: 'missing' }))).toEqual({
			label: 'calendar.state.missing',
			tone: 'warn'
		});
	});

	it('name their episodes in short and count those that are there', () => {
		const drop = entry({
			kind: 'series',
			episodes: [
				{ season: 2, number: 5, name: null, state: 'there' },
				{ season: 2, number: 6, name: null, state: 'missing' },
				{ season: 2, number: 7, name: null, state: 'missing' }
			],
			state: 'missing'
		});

		expect(episodesCode(drop)).toBe('S02E05–E07');
		expect(partlyThere(drop)).toBe(1);
		expect(partlyThere({ ...drop, state: 'there' })).toBeNull();
		expect(partlyThere({ ...drop, episodes: drop.episodes.slice(1) })).toBeNull();
	});
});
