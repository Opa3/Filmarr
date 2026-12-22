import { apiRequest } from './client.ts';
import type { ServiceStatus } from './services.ts';
import type { SectionChanges } from './settings.ts';

/** Section "audioarr" (backend/src/filmarr/core/settings/sections/audioarr.py). */
export interface AudioarrSettings {
	/** How Filmarr reaches AudioARR. */
	url: string;
	api_key_set: boolean;
	/** Address for links into AudioARR. Empty: `url`. */
	public_url: string;
	/** Let AudioARR fetch the access data for the AI, the channels and the download services. */
	share_settings: boolean;
	/** Let the suggestions of films and series also go by the audiobooks a person heard. */
	audiobooks_in_suggestions: boolean;
}

/**
 * Ask AudioARR for its version with the values of the form, saved or not. Nothing is saved.
 */
export function testAudioarr(changes: SectionChanges): Promise<ServiceStatus> {
	return apiRequest<ServiceStatus>('/companions/audioarr/test', {
		method: 'POST',
		json: changes
	});
}

/**
 * Settings that are entered once for both apps (backend/src/filmarr/api/v1/companion.py,
 * docs/einstellungen-teilen.md): how AudioARR's values compare with this app's, and taking them
 * over. Admins only.
 */

export type TransferGroup = 'ai' | 'channels' | 'downloads';

export const TRANSFER_GROUPS: readonly TransferGroup[] = ['ai', 'channels', 'downloads'];

/** `ok`, or why AudioARR's values are missing. */
export type TransferState =
	'ok' | 'off' | 'not_set_up' | 'unreachable' | 'refused' | 'outdated' | 'invalid';

export type RowStatus = 'new' | 'same' | 'different';

export interface TransferRow {
	section: string;
	field: string;
	/** A secret is compared but never shown: `own` and `other` are `null`. */
	secret: boolean;
	status: RowStatus;
	own: unknown;
	other: unknown;
}

export interface TransferPreview {
	state: TransferState;
	/** What went wrong, in English, from the connection. */
	message: string | null;
	/** AudioARR's version. */
	version: string | null;
	rows: TransferRow[];
}

export interface TransferResult {
	/** How many fields were written. */
	applied: number;
	/** Sections that could not be taken over, with the reason. */
	errors: Record<string, string>;
}

export interface Transferred {
	result: TransferResult;
	preview: TransferPreview;
}

export function previewTransfer(group: TransferGroup): Promise<TransferPreview> {
	return apiRequest<TransferPreview>(`/companion/transfer/${group}`);
}

export function takeOver(group: TransferGroup, overwrite: boolean): Promise<Transferred> {
	return apiRequest<Transferred>(`/companion/transfer/${group}`, {
		method: 'POST',
		json: { overwrite }
	});
}
