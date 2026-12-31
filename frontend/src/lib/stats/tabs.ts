// The three tabs of the statistics page. The address keeps the tab and the period.

import type { StatsPeriod } from '#lib/api/stats.ts';
import { defaultPeriod } from './figures.ts';

export const statsTabs = ['overview', 'people', 'tech'] as const;
export type StatsTab = (typeof statsTabs)[number];

/** The tab in the address (`?tab=people`), the overview when there is none or it is unknown. */
export function readTab(params: Pick<URLSearchParams, 'get'>): StatsTab {
	const value = params.get('tab');
	return statsTabs.find((tab) => tab === value) ?? 'overview';
}

/** The query for a tab and a period; the defaults need none. */
export function statsSearch(tab: StatsTab, period: StatsPeriod): string {
	const params = new URLSearchParams();
	if (tab !== 'overview') params.set('tab', tab);
	if (period !== defaultPeriod) params.set('period', period);
	const search = params.toString();
	return search ? `?${search}` : '';
}
