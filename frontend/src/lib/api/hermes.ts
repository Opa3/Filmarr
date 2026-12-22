import { apiRequest } from './client.ts';
import type { ServiceStatus } from './services.ts';
import { updateSection, type SectionChanges } from './settings.ts';

/**
 * The chat agent (Hermes Agent). Shapes follow backend/src/filmarr/api/v1/hermes.py and the
 * settings section `hermes` (backend/src/filmarr/core/settings/sections/hermes.py).
 */

export type HermesLanguage = 'de' | 'en';

/** Section "hermes" of the settings API. */
export interface HermesSettings {
	/** "Werkzeuge für den Agenten bereitstellen". Off: `/mcp` answers 404. */
	enabled: boolean;
	/** The person of Seerr every request of the agent is made for. `null`: not chosen yet. */
	seerr_user_id: number | null;
	/** The language of the sentences in the agent's answers. */
	language: HermesLanguage;
	/** "Eingriffe über den Agenten erlauben": the tools for interventions. Off after installing. */
	decisions: boolean;
	/** "Löschen über den Agenten erlauben": the tool `delete_title`. Off after installing. */
	deletions: boolean;
	/** "Personen unterscheiden": every tool asks who wrote (FP-22). Off after installing. */
	people: boolean;
}

/** Section "hermes_reports": what Filmarr tells the agent by itself. */
export interface HermesReportSettings {
	/** "Rückmeldungen senden". Off after the installation. */
	enabled: boolean;
	/** The route of the webhook in Hermes, e.g. `http://hermes:8644/webhooks/filmarr`. */
	webhook_url: string;
	/** The secret of the route is stored; it is never sent back. */
	webhook_secret_set: boolean;
	/** "Alle Anfragen melden": every request in Seerr, not only the agent's own. */
	all_requests: boolean;
}

export interface HermesTool {
	/** In Hermes it is called `mcp_filmarr_<name>`. */
	name: string;
	title: string;
	/** What the agent reads about the tool (English, as the agent gets it). */
	description: string;
	/** Changes nothing: only looks. */
	read_only: boolean;
	/** May remove something that cannot be brought back (a download, a title, files). */
	destructive: boolean;
	/** The switch that has to be on before Hermes sees the tool. `null`: no switch of its own. */
	switch: 'decisions' | 'deletions' | null;
}

export interface HermesStatus {
	/** The address to enter in Hermes. */
	mcp_url: string;
	token_set: boolean;
	tools: HermesTool[];
}

export interface SeerrAccount {
	id: number;
	display_name: string;
	jellyfin_username: string | null;
	is_admin: boolean;
	/** May request in Seerr. An account that may not, cannot be the agent's. */
	can_request: boolean;
}

/**
 * `ok`; `no_connection`: Seerr is not connected or switched off; `error`: Seerr did not answer,
 * `message` says why.
 */
export type SeerrAccountsState = 'ok' | 'no_connection' | 'error';

export interface SeerrAccounts {
	state: SeerrAccountsState;
	message: string;
	accounts: SeerrAccount[];
}

const PATH = '/hermes';

export function getHermesStatus(): Promise<HermesStatus> {
	return apiRequest<HermesStatus>(PATH);
}

/** The new token. It is shown once: Filmarr keeps a hash only. The old one stops working. */
export async function createHermesToken(): Promise<string> {
	const result = await apiRequest<{ token: string }>(`${PATH}/token`, { method: 'POST' });
	return result.token;
}

export function deleteHermesToken(): Promise<void> {
	return apiRequest<void>(`${PATH}/token`, { method: 'DELETE' });
}

/**
 * A new secret for the route of the reports. It is shown once; Hermes refuses reports signed
 * with the old one until the route has the new one.
 */
export async function createReportSecret(): Promise<string> {
	const result = await apiRequest<{ secret: string }>(`${PATH}/reports/secret`, {
		method: 'POST'
	});
	return result.secret;
}

/**
 * Sends a real, signed test report with the values of the form, saved or not, also while the
 * reports are off. Nothing is saved.
 */
export async function testReports(changes: SectionChanges): Promise<ServiceStatus> {
	const result = await apiRequest<{ ok: boolean; message: string }>(`${PATH}/reports/test`, {
		method: 'POST',
		json: changes
	});
	return { ok: result.ok, message: result.message, version: null, instance_name: null };
}

/** The people of Seerr, to choose the account of the agent from. */
export function getSeerrAccounts(): Promise<SeerrAccounts> {
	return apiRequest<SeerrAccounts>(`${PATH}/seerr-accounts`);
}

/** Choose the account of the agent; `null`: none (the agent then requests nothing). */
export function setSeerrAccount(id: number | null): Promise<HermesSettings> {
	return updateSection<HermesSettings>('hermes', { seerr_user_id: id });
}

/** How an account reads in the list: the name, with the Jellyfin name if that differs. */
export function accountLabel(account: SeerrAccount): string {
	const jellyfin = account.jellyfin_username;
	return jellyfin && jellyfin !== account.display_name
		? `${account.display_name} (${jellyfin})`
		: account.display_name;
}
