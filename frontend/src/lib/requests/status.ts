import type { RequestStatus } from '#lib/api/titles.ts';
import type { Badge } from '#lib/titles/status.ts';

/** A request of Seerr in one word: waits on a person, approved, declined, failed, done. */
export const requestWords: Record<RequestStatus, Badge> = {
	pending: { label: 'requests.status.pending', tone: 'warn' },
	approved: { label: 'requests.status.approved', tone: 'busy' },
	declined: { label: 'requests.status.declined', tone: 'muted' },
	failed: { label: 'requests.status.failed', tone: 'danger' },
	completed: { label: 'requests.status.completed', tone: 'ok' }
};

/** `S01, S02` for the seasons a request asks for; empty for a film or a whole series. */
export function seasonList(seasons: readonly number[]): string {
	return [...seasons]
		.sort((a, b) => a - b)
		.map((season) => `S${String(season).padStart(2, '0')}`)
		.join(', ');
}
