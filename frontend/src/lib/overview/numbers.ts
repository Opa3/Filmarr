/** The numbers of the start page, worked out from what the API counts. */
import type { Overview, SyncSource } from '#lib/api/overview.ts';
import type { HistoryEntry } from '#lib/api/titles.ts';

/** Stuck titles, whatever the problem. */
export function sumProblems(overview: Pick<Overview, 'problems'>): number {
	return Object.values(overview.problems).reduce((sum, count) => sum + (count ?? 0), 0);
}

/** Films and series in Jellyfin (with or without every subtitle). */
export function countThere(overview: Pick<Overview, 'titles'>): number {
	let count = 0;
	for (const statuses of Object.values(overview.titles)) {
		count += (statuses?.available ?? 0) + (statuses?.complete ?? 0);
	}
	return count;
}

/** What arrived last, each title once, newest first. */
export function latestArrivals(recent: readonly HistoryEntry[], limit: number): HistoryEntry[] {
	const seen = new Set<number>();
	const found: HistoryEntry[] = [];
	for (const entry of recent) {
		if (!entry.title || seen.has(entry.title.id)) continue;
		seen.add(entry.title.id);
		found.push(entry);
		if (found.length === limit) break;
	}
	return found;
}

/** Sources of the sync that failed the last time, the longest failing first. */
export function failingSources(sources: readonly SyncSource[]): SyncSource[] {
	return sources
		.filter((source) => source.failures > 0)
		.sort((a, b) => b.failures - a.failures || a.source.localeCompare(b.source));
}
