/** The numbers of the start page (FP-11.9). */
import { apiRequest } from './client.ts';
import type { HistoryEntry, Problem, TitleKind, TitleStatus } from './titles.ts';

/** One source of the sync, such as `radarr.queue` or `jellyfin.library`. */
export interface SyncSource {
	source: string;
	connection_id: number | null;
	last_run_at: string | null;
	last_ok_at: string | null;
	next_run_at: string | null;
	/** Failures in a row. */
	failures: number;
	last_error: string | null;
}

export interface Overview {
	/** Films and series by status, without removed ones. */
	titles: Partial<Record<TitleKind, Partial<Record<TitleStatus, number>>>>;
	/** Stuck titles by problem. */
	problems: Partial<Record<Problem, number>>;
	/** Requests waiting for a decision in Seerr. */
	requests_pending: number;
	/** Downloads in the queues (a season pack counts once). */
	downloads: number;
	/** Rows Filmarr could not match to a title: `queue`, `downloads`, `library`, `subtitles`. */
	unmatched: Record<string, number>;
	sources: SyncSource[];
	/** What arrived in Jellyfin last, newest first. */
	recent: HistoryEntry[];
}

export function getOverview(): Promise<Overview> {
	return apiRequest<Overview>('/overview');
}
