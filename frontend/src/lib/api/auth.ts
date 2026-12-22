import { apiRequest } from './client.ts';
import type { ServiceStatus } from './services.ts';

/** Shapes follow backend/src/filmarr/api/v1/auth.py. */

export type AuthMethod = 'local' | 'oidc' | 'api_key';

/** Admins do everything; readers (FP-22.3) look and change nothing. */
export type Role = 'admin' | 'reader';

export interface UserInfo {
	name: string;
	method: AuthMethod;
	role: Role;
}

export interface AuthStatus {
	authenticated: boolean;
	user: UserInfo | null;
	/** First start: no admin account yet. The login page asks for the setup code. */
	setup_required: boolean;
	oidc: { enabled: boolean; provider_name: string; auto_redirect: boolean };
}

export interface OidcSettings {
	enabled: boolean;
	issuer_url: string;
	client_id: string;
	client_secret_set: boolean;
	provider_name: string;
	username_claim: string;
	auto_redirect: boolean;
	/** Logging out of Filmarr also logs out of Keycloak. */
	logout_at_provider: boolean;
	/** For "Valid redirect URIs" of the client in Keycloak. */
	redirect_uri: string;
	/** For "Valid post logout redirect URIs" of the client in Keycloak. */
	post_logout_redirect_uri: string;
}

/** Only the fields that are sent change. `client_secret: ''` removes the secret. */
export type OidcUpdate = Partial<
	Omit<OidcSettings, 'client_secret_set' | 'redirect_uri' | 'post_logout_redirect_uri'>
> & {
	client_secret?: string;
};

export type RoleSource = 'group' | 'role';

/** Members of this group (or holders of this Keycloak role) get this role of Filmarr. */
export interface RoleMapping {
	source: RoleSource;
	/** Group (without the leading `/`) or Keycloak role. */
	value: string;
	role: Role;
}

export interface AuthSettings {
	admin_username: string;
	api_key_set: boolean;
	oidc: OidcSettings;
	/** Who gets in via Keycloak. The first match decides, no match: no access. */
	mappings: RoleMapping[];
}

const PATH = '/auth';

export function getAuthStatus(fetchImpl?: typeof fetch): Promise<AuthStatus> {
	return apiRequest<AuthStatus>(`${PATH}/status`, { fetch: fetchImpl });
}

export function login(username: string, password: string): Promise<AuthStatus> {
	return apiRequest<AuthStatus>(`${PATH}/login`, {
		method: 'POST',
		json: { username, password },
		handleUnauthorized: false
	});
}

/** First start: create the admin account with the code from the log. */
export function setup(setupCode: string, username: string, password: string): Promise<AuthStatus> {
	return apiRequest<AuthStatus>(`${PATH}/setup`, {
		method: 'POST',
		json: { setup_code: setupCode, username, password },
		handleUnauthorized: false
	});
}

/**
 * Ends the session. Resolves to the logout page of Keycloak, if the browser has to go there
 * too (setting `logout_at_provider`); Keycloak sends it back to the login page afterwards.
 */
export async function logout(): Promise<string | null> {
	const result = await apiRequest<{ provider_logout_url: string | null } | undefined>(
		`${PATH}/logout`,
		{ method: 'POST', handleUnauthorized: false }
	);
	return result?.provider_logout_url ?? null;
}

/** Full page navigation to Keycloak (not a fetch): the browser has to follow the redirects. */
export function oidcLoginUrl(next: string): string {
	return `/api/v1${PATH}/oidc/login?next=${encodeURIComponent(next)}`;
}

/** `currentPassword` is `null` after a Keycloak login: then it is not asked for. */
export function changePassword(currentPassword: string | null, newPassword: string): Promise<void> {
	return apiRequest<void>(`${PATH}/password`, {
		method: 'POST',
		json: { current_password: currentPassword, new_password: newPassword },
		handleUnauthorized: false
	});
}

/** Logs out every session except this one. */
export function revokeSessions(): Promise<void> {
	return apiRequest<void>(`${PATH}/sessions/revoke`, { method: 'POST' });
}

/** The new key. It is shown once: Filmarr keeps a hash only. */
export async function createApiKey(): Promise<string> {
	const result = await apiRequest<{ api_key: string }>(`${PATH}/api-key`, { method: 'POST' });
	return result.api_key;
}

export function deleteApiKey(): Promise<void> {
	return apiRequest<void>(`${PATH}/api-key`, { method: 'DELETE' });
}

export function getAuthSettings(): Promise<AuthSettings> {
	return apiRequest<AuthSettings>(`${PATH}/settings`);
}

export function updateOidc(changes: OidcUpdate): Promise<OidcSettings> {
	return apiRequest<OidcSettings>(`${PATH}/oidc`, { method: 'PATCH', json: changes });
}

/** Test with the values of the form. Nothing is saved; a left-out secret is the stored one. */
export function testOidc(changes: OidcUpdate = {}): Promise<ServiceStatus> {
	return apiRequest<ServiceStatus>(`${PATH}/oidc/test`, { method: 'POST', json: changes });
}

/**
 * Replace who gets in via Keycloak. 409 with the code `lockout` if the account that asks would
 * lose its own access.
 */
export function saveRoleMappings(mappings: RoleMapping[]): Promise<RoleMapping[]> {
	return apiRequest<RoleMapping[]>(`${PATH}/roles`, { method: 'PUT', json: { mappings } });
}

/** What the fields of a 422 of `updateOidc` and `testOidc` say, by field name. */
export function oidcErrors(detail: unknown): Record<string, string> {
	const inner = (detail as { detail?: unknown } | undefined)?.detail;
	if (!inner || typeof inner !== 'object' || Array.isArray(inner)) return {};
	const errors: Record<string, string> = {};
	for (const [field, reason] of Object.entries(inner)) {
		if (typeof reason === 'string') errors[field] = reason;
	}
	return errors;
}

/**
 * Where to go after the login: paths on this site only, never an external address (open
 * redirect), never the API and never the login page itself. The same rule as
 * `safe_next_path` in the backend.
 */
export function safeNext(value: string | null | undefined): string {
	if (!value || !value.startsWith('/') || value.startsWith('//')) return '/';
	if (/[\\\r\n\t]/.test(value)) return '/';
	if (value.startsWith('/api/')) return '/';
	if (value === '/login' || /^\/login[/?#]/.test(value)) return '/';
	return value;
}

/**
 * Where the browser has to go instead of the page it asked for, `null`: it may stay. Without a
 * login everything leads to the login page, which remembers the page asked for; with one, the
 * login page leads on to that page. While the login state is unknown (Filmarr not reachable)
 * nobody is sent anywhere.
 */
export function redirectFor(
	auth: AuthStatus | null,
	url: Pick<URL, 'pathname' | 'search' | 'searchParams'>,
	loginPath = '/login'
): string | null {
	if (!auth) return null;
	const onLoginPage = url.pathname.replace(/\/+$/, '') === loginPath;
	if (!auth.authenticated && !onLoginPage) {
		const asked = url.pathname + url.search;
		return asked === '/' ? loginPath : `${loginPath}?next=${encodeURIComponent(asked)}`;
	}
	if (auth.authenticated && onLoginPage) return safeNext(url.searchParams.get('next'));
	return null;
}
