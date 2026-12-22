/** What loads right now and what happened to films and series (FP-11.9). */
import { apiRequest } from './client.ts';
import type { HistoryEntry, QueueDownload, Title } from './titles.ts';

export interface QueueEntry extends QueueDownload {
	/** `null`: Radarr or Sonarr load something for no title they know. */
	title: Title | null;
}

/** Everything in the queues of Radarr and Sonarr, one entry per download, oldest first. */
export function listQueue(): Promise<QueueEntry[]> {
	return apiRequest<QueueEntry[]>('/activity/queue');
}

export interface HistoryQuery {
	/** Event types; empty or left out: all. */
	types?: readonly string[];
	titleId?: number;
	limit?: number;
	offset?: number;
}

export function historySearch(query: HistoryQuery): string {
	const params = new URLSearchParams();
	for (const type of query.types ?? []) params.append('type', type);
	if (query.titleId !== undefined) params.set('title_id', String(query.titleId));
	if (query.limit !== undefined) params.set('limit', String(query.limit));
	if (query.offset) params.set('offset', String(query.offset));
	const text = params.toString();
	return text ? `?${text}` : '';
}

/** Newest first. */
export function listHistory(query: HistoryQuery = {}): Promise<HistoryEntry[]> {
	return apiRequest<HistoryEntry[]>(`/activity/history${historySearch(query)}`);
}
