/**
 * The releases Radarr and Sonarr do not load any more, and letting one be loaded again
 * (backend/src/filmarr/api/v1/blocklist.py). Admins only.
 */
import { ApiError, apiRequest } from './client.ts';
import type { TitleKind } from './titles.ts';

export type BlockingService = 'radarr' | 'sonarr';

export interface BlockedRelease {
	service: BlockingService;
	/** The number belongs to the service, so it is unique only together with it. */
	id: number;
	release: string | null;
	/** `null`: Filmarr does not know the film or series (any more). */
	title: { id: number; kind: TitleKind; name: string; year: number | null } | null;
	blocked_at: string | null;
	/** Why, in the service's own words. */
	message: string | null;
	indexer: string | null;
	protocol: string;
	quality: string | null;
}

export interface Blocklist {
	/** Newest first, both services together. */
	items: BlockedRelease[];
	/** Services that could not be asked: their part is missing. */
	failed: { service: BlockingService; code: string }[];
	/** Services that block more than what is listed. */
	more: BlockingService[];
}

export function listBlocked(): Promise<Blocklist> {
	return apiRequest<Blocklist>('/blocklist');
}

/** Take a release off the blocklist, with every entry it has there. */
export function unblock(blocked: Pick<BlockedRelease, 'service' | 'id'>): Promise<void> {
	return apiRequest<void>(`/blocklist/${blocked.service}/${blocked.id}`, { method: 'DELETE' });
}

/** Whether lifting failed because the release is not on the list any more. */
export function alreadyLifted(error: unknown): boolean {
	return error instanceof ApiError && error.status === 404;
}
