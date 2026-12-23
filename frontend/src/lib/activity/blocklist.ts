/** What the card "Sperrliste" shows of the blocklists of Radarr and Sonarr. */
import type { BlockedRelease, BlockingService } from '#lib/api/blocklist.ts';
import type { Text } from '#lib/i18n/translate.ts';

export const serviceNames: Record<BlockingService, string> = {
	radarr: 'Radarr',
	sonarr: 'Sonarr'
};

/** How many rows the card shows at first, and how many "Mehr zeigen" adds. */
export const FIRST_ROWS = 5;
export const MORE_ROWS = 25;

export function rowKey(blocked: Pick<BlockedRelease, 'service' | 'id'>): string {
	return `${blocked.service}:${blocked.id}`;
}

/**
 * Why a release is blocked. The service has one sentence for everything that was blocked by
 * hand, by Filmarr or in the service itself; what made a download fail comes from the download
 * client and stays as it is (`text`).
 */
export function whyBlocked(
	blocked: Pick<BlockedRelease, 'message' | 'service'>
): Text | { text: string } | null {
	const message = blocked.message?.trim();
	if (!message) return null;
	if (/^manually marked as failed\.?$/i.test(message)) {
		return {
			key: 'activity.blocklist.byHand',
			params: { service: serviceNames[blocked.service] }
		};
	}
	return { text: message };
}

/** The releases whose name, title or indexer holds every word of `query`. */
export function findBlocked(items: readonly BlockedRelease[], query: string): BlockedRelease[] {
	const words = query.toLowerCase().split(/\s+/).filter(Boolean);
	if (words.length === 0) return [...items];
	return items.filter((item) => {
		const text = [item.release?.replaceAll('.', ' '), item.release, item.title?.name, item.indexer]
			.filter(Boolean)
			.join(' ')
			.toLowerCase();
		return words.every((word) => text.includes(word));
	});
}
