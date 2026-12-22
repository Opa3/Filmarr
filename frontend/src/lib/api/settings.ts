import { ApiError, apiRequest } from './client.ts';

/**
 * Settings as the general settings API returns them (backend/src/filmarr/api/v1/settings.py).
 * Secrets never come back: `<field>_set` says whether one is stored. Only sections that the
 * backend exposes are served; every area describes the shape of its own section.
 */

/** Section "general" (backend/src/filmarr/core/settings/sections/general.py). */
export interface GeneralSettings {
	/** Address of Filmarr as the browser uses it, for links and the way back from Keycloak. */
	public_url: string;
}

/** Fields to change. A secret that is left out stays as it is; `null` removes it. */
export type SectionChanges = Record<string, unknown>;

export function getSection<T extends object>(section: string): Promise<T> {
	return apiRequest<T>(`/settings/${encodeURIComponent(section)}`);
}

/** Change some fields of a section. Resolves to the section as it is afterwards. */
export function updateSection<T extends object>(
	section: string,
	changes: SectionChanges
): Promise<T> {
	return apiRequest<T>(`/settings/${encodeURIComponent(section)}`, {
		method: 'PATCH',
		json: changes
	});
}

/**
 * Field errors of a refused change (HTTP 422), by field name. Nested fields are joined with
 * dots, e.g. `mappings.0.value`. Errors that belong to no field are under `''`.
 */
export function fieldErrors(error: unknown): Record<string, string> {
	if (!(error instanceof ApiError) || error.status !== 422) return {};
	const detail = (error.detail as { detail?: unknown } | undefined)?.detail;
	if (!Array.isArray(detail)) return {};

	const errors: Record<string, string> = {};
	for (const item of detail) {
		if (typeof item !== 'object' || item === null) continue;
		const { loc, msg } = item as { loc?: unknown; msg?: unknown };
		const path = Array.isArray(loc) ? loc.slice(loc[0] === 'body' ? 1 : 0).join('.') : '';
		if (!(path in errors)) errors[path] = typeof msg === 'string' ? msg : '';
	}
	return errors;
}
