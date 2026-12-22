import { problemOf } from '#lib/api/problems.ts';
import { t } from '#lib/i18n/index.svelte.ts';

/**
 * What a failed call of the Hermes API says to a person: the backend's own words, else the
 * HTTP status, else that Filmarr is not reachable.
 */
export function describeProblem(cause: unknown): string {
	const found = problemOf(cause);
	if (found.message) return found.message;
	return found.status === null ? t('error.network') : t('error.http', { status: found.status });
}
