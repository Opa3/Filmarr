/**
 * The state of a download in one word: what Radarr or Sonarr do with it comes first (an
 * import that waits on a person, a failure), then what the client does (loads, stalls, pauses).
 */
import type { QueueDownload } from '#lib/api/titles.ts';
import type { Badge } from './status.ts';

export type DownloadWord =
	| 'held'
	| 'queued'
	| 'downloading'
	| 'paused'
	| 'stalled'
	| 'processing'
	| 'loaded'
	| 'importing'
	| 'importBlocked'
	| 'warning'
	| 'failed';

export const downloadWords: Record<DownloadWord, Badge> = {
	held: { label: 'titles.download.held', tone: 'muted' },
	queued: { label: 'titles.download.queued', tone: 'muted' },
	downloading: { label: 'titles.download.downloading', tone: 'busy' },
	paused: { label: 'titles.download.paused', tone: 'muted' },
	stalled: { label: 'titles.download.stalled', tone: 'danger' },
	processing: { label: 'titles.download.processing', tone: 'busy' },
	loaded: { label: 'titles.download.loaded', tone: 'ok' },
	importing: { label: 'titles.download.importing', tone: 'busy' },
	importBlocked: { label: 'titles.download.importBlocked', tone: 'warn' },
	warning: { label: 'titles.download.warning', tone: 'warn' },
	failed: { label: 'titles.download.failed', tone: 'danger' }
};

export function downloadWord(
	item: Pick<
		QueueDownload,
		'download_id' | 'status' | 'tracked_state' | 'tracked_status' | 'client'
	>
): DownloadWord {
	const tracked = item.tracked_state;
	if (tracked === 'importBlocked') return 'importBlocked';
	if (tracked === 'failed' || tracked === 'failedPending' || item.status === 'failed') {
		return 'failed';
	}
	if (tracked === 'importPending' || tracked === 'importing') return 'importing';
	if (item.download_id === null || item.status === 'delay') return 'held';
	const client = item.client?.state;
	if (client === 'error' || client === 'failed') return 'failed';
	if (client === 'stalled') return 'stalled';
	if (item.tracked_status === 'warning' || item.status === 'warning') return 'warning';
	switch (client ?? item.status) {
		case 'queued':
			return 'queued';
		case 'paused':
			return 'paused';
		case 'processing':
			return 'processing';
		case 'completed':
		case 'seeding':
			return 'loaded';
		default:
			return 'downloading';
	}
}
