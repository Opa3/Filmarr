import type { QueueDownload } from '#lib/api/titles.ts';
import { downloadWord } from '#lib/titles/downloads.ts';

/** How fast everything loads together, in bytes per second; `null`: nothing loads. */
export function totalSpeed(items: readonly QueueDownload[]): number | null {
	const loading = items.filter((item) => downloadWord(item) === 'downloading');
	if (loading.length === 0) return null;
	return loading.reduce((sum, item) => sum + (item.client?.speed ?? 0), 0);
}
