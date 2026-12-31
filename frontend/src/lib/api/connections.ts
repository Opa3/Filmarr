import { apiRequest } from './client.ts';
import type { ServiceStatus } from './services.ts';

/**
 * Connections to the services (backend/src/filmarr/api/v1/connections.py, docs/verbindungen.md).
 * One connection per kind. Credentials go in and never come back: `api_key_set` and
 * `password_set` say whether one is stored.
 */

export const connectionKinds = [
	'seerr',
	'radarr',
	'sonarr',
	'sabnzbd',
	'qbittorrent',
	'prowlarr',
	'jellyfin',
	'bazarr',
	'tdarr'
] as const;
export type ConnectionKind = (typeof connectionKinds)[number];

/**
 * `api_key_or_login`: qBittorrent takes an API key (from 5.2 on) or user and password.
 * `api_key_optional`: Tdarr takes a key only while its sign-in is on.
 */
export type Authentication = 'api_key' | 'api_key_or_login' | 'api_key_optional';

/**
 * `unknown`: not checked yet; `down`: not reachable; `auth_failed`: the service does not let
 * Filmarr in; `no_adapter`: this version of Filmarr cannot talk to it yet.
 */
export type ConnectionState = 'unknown' | 'ok' | 'down' | 'auth_failed' | 'no_adapter';

export interface ConnectionKindInfo {
	kind: ConnectionKind;
	label: string;
	authentication: Authentication;
	default_port: number;
	/** JSON schema of the options of this kind. */
	options: { properties?: Record<string, unknown> };
	/** The service can send webhooks that Filmarr reads. */
	webhooks: boolean;
	/** Filmarr can enter its webhook in the service by itself. */
	installs_webhook: boolean;
	/** This version of Filmarr can talk to the service. */
	adapter_available: boolean;
}

/** Options of SABnzbd and qBittorrent; the other kinds have none. */
export interface ConnectionOptions {
	categories?: string[];
}

export interface Connection {
	id: number;
	kind: ConnectionKind;
	name: string;
	base_url: string;
	public_url: string | null;
	/** Where links to the service point: `public_url`, otherwise `base_url`. */
	link_url: string;
	username: string | null;
	api_key_set: boolean;
	password_set: boolean;
	options: ConnectionOptions;
	enabled: boolean;
	state: ConnectionState;
	checked_at: string | null;
	last_ok_at: string | null;
	/** Failed checks in a row. */
	failures: number;
	/** What the service reported at the last check that reached it. */
	version: string | null;
	instance_name: string | null;
	last_error: string | null;
	/** Where the service sends its webhooks; `null` for kinds without. */
	webhook_path: string | null;
	last_webhook_at: string | null;
	created_at: string;
	updated_at: string;
}

/** A new connection. Name left out: the name of the kind. */
export interface ConnectionDraft {
	kind: ConnectionKind;
	name?: string;
	base_url: string;
	public_url?: string;
	username?: string;
	api_key?: string;
	password?: string;
	options?: ConnectionOptions;
	enabled?: boolean;
}

/**
 * Fields to change. A credential that is left out keeps its value; `null` or `''` removes it,
 * also `public_url` and `username`.
 */
export type ConnectionChanges = Partial<{
	name: string;
	base_url: string;
	public_url: string | null;
	username: string | null;
	api_key: string | null;
	password: string | null;
	options: ConnectionOptions;
	enabled: boolean;
}>;

export interface ConnectionTest extends ServiceStatus {
	state: ConnectionState;
}

/** What a service needs to send webhooks to Filmarr. Either way works. */
export interface WebhookAccess {
	/** Goes behind the address of Filmarr as the service reaches it. */
	path: string;
	/** Value of the header `Authorization`. */
	authorization: string;
	/** HTTP Basic (Radarr, Sonarr); only the password counts. */
	username: string;
	password: string;
}

export interface WebhookInstall {
	ok: boolean;
	message: string;
	/** Seerr's one webhook calls somewhere else; nothing was changed. */
	in_use: boolean;
	/** The address the service calls now, or would have. */
	url: string;
}

const BASE = '/connections';

export function listKinds(): Promise<ConnectionKindInfo[]> {
	return apiRequest<ConnectionKindInfo[]>(`${BASE}/kinds`);
}

export function listConnections(): Promise<Connection[]> {
	return apiRequest<Connection[]>(BASE);
}

export function getConnection(id: number): Promise<Connection> {
	return apiRequest<Connection>(`${BASE}/${id}`);
}

export function createConnection(draft: ConnectionDraft): Promise<Connection> {
	return apiRequest<Connection>(BASE, { method: 'POST', json: draft });
}

export function updateConnection(id: number, changes: ConnectionChanges): Promise<Connection> {
	return apiRequest<Connection>(`${BASE}/${id}`, { method: 'PATCH', json: changes });
}

export function deleteConnection(id: number): Promise<void> {
	return apiRequest<void>(`${BASE}/${id}`, { method: 'DELETE' });
}

/** Try values before saving them. Nothing is stored. */
export function testDraft(draft: ConnectionDraft): Promise<ConnectionTest> {
	return apiRequest<ConnectionTest>(`${BASE}/test`, { method: 'POST', json: draft });
}

/**
 * Without changes: check the stored connection now and store the result. With changes: test
 * those (a credential that is left out is the stored one) and store nothing.
 */
export function testConnection(id: number, changes?: ConnectionChanges): Promise<ConnectionTest> {
	const json = changes && Object.keys(changes).length > 0 ? changes : undefined;
	return apiRequest<ConnectionTest>(`${BASE}/${id}/test`, { method: 'POST', json });
}

export function getWebhook(id: number): Promise<WebhookAccess> {
	return apiRequest<WebhookAccess>(`${BASE}/${id}/webhook`);
}

/** A new secret; the service has to get it, until then its webhooks are refused. */
export function renewWebhook(id: number): Promise<WebhookAccess> {
	return apiRequest<WebhookAccess>(`${BASE}/${id}/webhook/renew`, { method: 'POST' });
}

/**
 * Enter Filmarr's webhook in Radarr, Sonarr or Seerr. `address` is where the service reaches
 * Filmarr (empty: the address from the general settings, else the one of the browser's
 * request). `replace` takes over Seerr's webhook if it calls somewhere else.
 */
export function installWebhook(
	id: number,
	wish: { address?: string; replace?: boolean } = {}
): Promise<WebhookInstall> {
	return apiRequest<WebhookInstall>(`${BASE}/${id}/webhook/install`, {
		method: 'POST',
		json: wish
	});
}
