import { apiRequest } from './client.ts';
import type { ServiceStatus } from './services.ts';
import type { SectionChanges } from './settings.ts';

/** Shapes follow backend/src/filmarr/api/v1/update.py (docs/updates.md). */

/** Section "updates" (backend/src/filmarr/core/settings/sections/updates.py). */
export interface UpdatesSettings {
	/** Whether Filmarr asks GitHub for new releases at all. */
	enabled: boolean;
	github_token_set: boolean;
}

/**
 * `off`: switched off, nobody is asked. `ok`: GitHub answered. The others say why it did not:
 * the repository is not visible without a fitting token, the token is refused, the limit is
 * reached, GitHub
 * is not reachable, the answer makes no sense.
 */
export type UpdateStatus =
	'off' | 'ok' | 'needs_token' | 'token_rejected' | 'rate_limited' | 'unreachable' | 'invalid';

export interface ReleaseInfo {
	/** `0.5.0`, as the compose file names the tag. */
	version: string;
	name: string;
	/** The notes in Markdown. Shown as text through `releaseNotes`, never as HTML. */
	notes: string;
	published_at: string;
	/** The page of the release on GitHub. */
	url: string;
}

export interface UpdateInfo {
	status: UpdateStatus;
	/** What went wrong, in English, as the connection words it. */
	message: string | null;
	/** The running version. */
	current: string;
	/** It is a release version, so it can be compared. */
	current_known: boolean;
	update_available: boolean;
	/** The highest release there is, also when it is not newer than the running one. */
	latest: ReleaseInfo | null;
	/** Newer than the running version, the highest first, at most ten. */
	newer: ReleaseInfo[];
	/** The image without a tag, `ghcr.io/opa3/filmarr`. */
	image: string;
	/** `image: ghcr.io/opa3/filmarr:0.5.0`, only while a newer release exists. */
	compose_line: string | null;
	/** Name of the container in the compose file, for `yams start <service>`. */
	service: string;
	checked_at: string | null;
}

/** Whether a newer release exists. Shared for six hours; `refresh` asks GitHub now. */
export function getUpdate(refresh = false): Promise<UpdateInfo> {
	return apiRequest<UpdateInfo>(`/system/update${refresh ? '?refresh=true' : ''}`);
}

/**
 * Read the releases on GitHub with the values of the form, saved or not, and name the newest.
 * Nothing is saved.
 */
export function testUpdates(changes: SectionChanges): Promise<ServiceStatus> {
	return apiRequest<ServiceStatus>('/system/update/test', { method: 'POST', json: changes });
}
