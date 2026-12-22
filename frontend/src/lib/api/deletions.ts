/**
 * Deleting a film or a series from Radarr or Sonarr (FP-14, backend/src/filmarr/api/v1/
 * deletions.py, docs/eingriffe.md), or seasons of a series with their files (FP-21.1,
 * docs/aufraeumen.md). Two calls: the plan says what goes and gives a code, and only the deletion
 * with that code deletes.
 */
import { ApiError, apiRequest } from './client.ts';

export interface DeletionPlan {
	title_id: number;
	name: string;
	kind: 'movie' | 'series';
	year: number | null;
	service: 'radarr' | 'sonarr';
	/** The folder goes from disk as well. */
	files: boolean;
	/** The folder of the title. */
	path: string | null;
	size_bytes: number;
	/** Film: 1 with a file. Series: episodes with a file (of `seasons`, if given). */
	file_count: number;
	/** Only these seasons go, with their files; empty: the whole title. */
	seasons: number[];
	/** For `deleteTitle`, valid until `expires_at` and only once. */
	confirm: string;
	expires_at: string;
}

export interface Deleted {
	title_id: number;
	service: 'radarr' | 'sonarr';
	files: boolean;
	seasons: number[];
}

export const deletionCodes = [
	'unknown_title',
	'not_managed',
	'unknown_season',
	'no_connection',
	'confirm',
	'changed',
	'gone',
	'refused',
	'auth',
	'unreachable'
] as const;
export type DeletionCode = (typeof deletionCodes)[number];

/** What Radarr or Sonarr hold of the title (or of these seasons) now. Deletes nothing. */
export function planDeletion(
	titleId: number,
	files: boolean,
	seasons: number[] = []
): Promise<DeletionPlan> {
	return apiRequest<DeletionPlan>('/deletions/plan', {
		method: 'POST',
		json: { title_id: titleId, files, ...(seasons.length > 0 ? { seasons } : {}) }
	});
}

/** Deletes what the plan with this code said. */
export function deleteTitle(plan: DeletionPlan): Promise<Deleted> {
	return apiRequest<Deleted>('/deletions', {
		method: 'POST',
		json: {
			title_id: plan.title_id,
			files: plan.files,
			...(plan.seasons.length > 0 ? { seasons: plan.seasons } : {}),
			confirm: plan.confirm
		}
	});
}

/** The code of a refused plan or deletion; `null` for one the page does not know. */
export function deletionCode(error: unknown): DeletionCode | null {
	if (!(error instanceof ApiError)) return null;
	const detail = (error.detail as { detail?: unknown } | undefined)?.detail;
	if (typeof detail !== 'object' || detail === null) return null;
	const code = (detail as { code?: unknown }).code;
	return deletionCodes.includes(code as DeletionCode) ? (code as DeletionCode) : null;
}
