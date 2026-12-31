/** The statistics of the converting: their place in the address and the numbers they tell. */
import type { SavedTally, SavingsStats } from '#lib/api/transcoding.ts';
import type { StatsPeriod } from '#lib/api/stats.ts';
import { defaultPeriod } from '#lib/stats/figures.ts';

/** "Verkleinern" shows where converting stands, or what it has gained. */
export type View = 'overview' | 'stats';

export function readView(params: Pick<URLSearchParams, 'get'>): View {
	return params.get('view') === 'stats' ? 'stats' : 'overview';
}

export function savingsSearch(view: View, period: StatsPeriod): string {
	if (view === 'overview') return '';
	return period === defaultPeriod ? '?view=stats' : `?view=stats&period=${period}`;
}

/** Bytes saved by the end of each period. */
export function runningTotals(stats: SavingsStats): { films: number; episodes: number }[] {
	let films = stats.earlier_films;
	let episodes = stats.earlier_episodes;
	return stats.buckets.map((bucket) => {
		films += bucket.films;
		episodes += bucket.episodes;
		return { films, episodes };
	});
}

export function savedBytes(tally: SavedTally): number {
	return tally.before_bytes - tally.after_bytes;
}

/** The share the converted files lost, from 0 to 1; `null` before the first one. */
export function smallerShare(stats: SavingsStats): number | null {
	const before = stats.films.before_bytes + stats.episodes.before_bytes;
	if (before <= 0) return null;
	return (savedBytes(stats.films) + savedBytes(stats.episodes)) / before;
}

/** Bytes saved per file. */
export function average(tally: SavedTally): number | null {
	return tally.files > 0 ? savedBytes(tally) / tally.files : null;
}

/** How many more films of the converted size fit into the room gained; `null`: none to tell. */
export function roomForFilms(stats: SavingsStats): number | null {
	if (stats.films.files === 0 || stats.films.after_bytes <= 0) return null;
	const film = stats.films.after_bytes / stats.films.files;
	const count = Math.floor((savedBytes(stats.films) + savedBytes(stats.episodes)) / film);
	return count > 0 ? count : null;
}
