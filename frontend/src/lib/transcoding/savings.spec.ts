import { describe, expect, it } from 'vitest';

import type { SavedTally, SavingsStats } from '#lib/api/transcoding.ts';
import {
	average,
	readView,
	roomForFilms,
	runningTotals,
	savingsSearch,
	smallerShare
} from './savings.ts';

const tally = (files: number, before: number, after: number): SavedTally => ({
	files,
	before_bytes: before,
	after_bytes: after,
	seconds: 0,
	timed: 0
});

function stats(values: Partial<SavingsStats> = {}): SavingsStats {
	return {
		period: 'weeks',
		zone: 'Europe/Berlin',
		films: tally(0, 0, 0),
		episodes: tally(0, 0, 0),
		earlier_films: 0,
		earlier_episodes: 0,
		buckets: [],
		largest: [],
		speed: null,
		gpu_files: 0,
		cpu_files: 0,
		open_files: 0,
		open_bytes: 0,
		expected_bytes: null,
		since: null,
		...values
	};
}

describe('the view in the address', () => {
	it('opens the overview unless the statistics are asked for', () => {
		expect(readView(new URLSearchParams())).toBe('overview');
		expect(readView(new URLSearchParams('view=stats'))).toBe('stats');
		expect(readView(new URLSearchParams('view=other'))).toBe('overview');
	});

	it('keeps the period only where it differs from the usual twelve weeks', () => {
		expect(savingsSearch('overview', 'days')).toBe('');
		expect(savingsSearch('stats', 'weeks')).toBe('?view=stats');
		expect(savingsSearch('stats', 'months')).toBe('?view=stats&period=months');
	});
});

describe('the numbers told from the statistics', () => {
	it('adds each period to what was saved before it', () => {
		const numbers = stats({
			earlier_films: 10,
			earlier_episodes: 1,
			buckets: [
				{ start: '2026-12-07', files: 1, films: 5, episodes: 2 },
				{ start: '2026-12-14', files: 0, films: 0, episodes: 0 }
			]
		});

		expect(runningTotals(numbers)).toEqual([
			{ films: 15, episodes: 3 },
			{ films: 15, episodes: 3 }
		]);
	});

	it('tells by how much the converted files got smaller, films and episodes together', () => {
		const numbers = stats({ films: tally(1, 90, 30), episodes: tally(2, 10, 10) });

		expect(smallerShare(numbers)).toBe(0.6);
		expect(smallerShare(stats())).toBeNull();
	});

	it('tells the average gain per file', () => {
		expect(average(tally(4, 100, 20))).toBe(20);
		expect(average(tally(0, 0, 0))).toBeNull();
	});

	it('tells how many more converted films fit into the room gained', () => {
		const numbers = stats({ films: tally(2, 200, 40), episodes: tally(1, 30, 10) });

		// 180 gained, a converted film takes 20.
		expect(roomForFilms(numbers)).toBe(9);
		expect(roomForFilms(stats({ episodes: tally(1, 30, 10) }))).toBeNull();
		expect(roomForFilms(stats({ films: tally(1, 30, 29) }))).toBeNull();
	});
});
