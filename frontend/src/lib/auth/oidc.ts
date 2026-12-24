import { oidcErrors, testOidc, updateOidc, type OidcUpdate } from '#lib/api/auth.ts';
import { ApiError } from '#lib/api/client.ts';
import type { SectionDef } from '#lib/settings/form.ts';

/**
 * The Keycloak settings as a form of the settings kit. They have an API of their own
 * (`/api/v1/auth/oidc`), so the def names where to save and how to test; the page hands the
 * values in, which it loads together with the rest of the login settings.
 */
export const oidc: SectionDef = {
	section: 'oidc',
	title: 'security.oidc.title',
	description: 'security.oidc.text',
	// Worked out by the backend, shown below the form for copying into Keycloak.
	ignore: ['redirect_uri', 'post_logout_redirect_uri'],
	fields: [
		{ name: 'enabled', kind: 'toggle', label: 'security.oidc.enabled' },
		{
			name: 'issuer_url',
			kind: 'url',
			label: 'security.oidc.issuer',
			help: 'security.oidc.issuerHint'
		},
		{ name: 'client_id', kind: 'text', label: 'security.oidc.clientId' },
		{
			name: 'client_secret',
			kind: 'secret',
			label: 'security.oidc.clientSecret',
			sentTo: ['issuer_url']
		},
		{ name: 'provider_name', kind: 'text', label: 'security.oidc.providerName' },
		{
			name: 'username_claim',
			kind: 'text',
			label: 'security.oidc.usernameClaim',
			help: 'security.oidc.usernameClaimHint'
		},
		{
			name: 'auto_redirect',
			kind: 'toggle',
			label: 'security.oidc.autoRedirect',
			help: 'security.oidc.autoRedirectHint'
		},
		{
			name: 'logout_at_provider',
			kind: 'toggle',
			label: 'security.oidc.logoutAtProvider',
			help: 'security.oidc.logoutAtProviderHint'
		}
	],
	// The form only sends fields named above, which are the fields of an `OidcUpdate`.
	save: (changes) => updateOidc(changes as OidcUpdate),
	test: (changes) => testOidc(changes as OidcUpdate),
	errorsOf: (error) => (error instanceof ApiError ? oidcErrors(error.detail) : {})
};
