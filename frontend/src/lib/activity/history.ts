/** The filter of the history on the page "Aktivität", kept in the address. */
import { historyGroups, type HistoryGroup } from '#lib/titles/history.ts';

export const historyShows = ['all', ...(Object.keys(historyGroups) as HistoryGroup[])] as const;
export type HistoryShow = 'all' | HistoryGroup;

export function readHistoryShow(params: Pick<URLSearchParams, 'get'>): HistoryShow {
	const value = params.get('show');
	return value !== null && Object.hasOwn(historyGroups, value) ? (value as HistoryGroup) : 'all';
}

export function historyShowSearch(show: HistoryShow): string {
	return show === 'all' ? '' : `?show=${show}`;
}

/** The event types the API is asked for; empty: all. */
export function historyShowTypes(show: HistoryShow): readonly string[] {
	return show === 'all' ? [] : historyGroups[show];
}
