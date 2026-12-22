import type { SyncSource } from '#lib/api/overview.ts';
import type { HistoryEntry, Title } from '#lib/api/titles.ts';
import { describe, expect, it } from 'vitest';
import { countThere, failingSources, latestArrivals, sumProblems } from './numbers.ts';

describe('the numbers of the overview', () => {
	it('add up stuck titles and what is in Jellyfin', () => {
		expect(sumProblems({ problems: { stalled: 2, import_blocked: 1 } })).toBe(3);
		expect(
			countThere({
				titles: {
					movie: { available: 2, complete: 5, wanted: 1 },
					series: { complete: 1, partial: 3 }
				}
			})
		).toBe(11);
	});

	it('show each title that arrived once, newest first', () => {
		const entry = (id: number, titleId: number | null): HistoryEntry =>
			({ id, title: titleId === null ? null : ({ id: titleId } as Title) }) as HistoryEntry;
		const found = latestArrivals([entry(9, 1), entry(8, 1), entry(7, null), entry(6, 2)], 6);
		expect(found.map((item) => item.id)).toEqual([9, 6]);
	});

	it('name the sources that fail, the longest failing first', () => {
		const source = (name: string, failures: number): SyncSource =>
			({ source: name, failures }) as SyncSource;
		expect(
			failingSources([source('a', 0), source('b', 1), source('c', 4)]).map((s) => s.source)
		).toEqual(['c', 'b']);
	});
});
