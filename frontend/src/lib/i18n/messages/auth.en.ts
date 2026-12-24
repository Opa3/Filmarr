import type de from './auth.de.ts';

const messages: Record<keyof typeof de, string> = {
	'auth.username': 'User name',
	'auth.password': 'Password',
	'auth.passwordRepeat': 'Repeat password',
	'auth.passwordRules': 'At least 10 characters.',
	'auth.login.title': 'Sign in',
	'auth.login.submit': 'Sign in',
	'auth.login.withProvider': 'Sign in with {provider}',
	'auth.login.local': 'or with the local admin account',
	'auth.setup.title': 'Set up Filmarr',
	'auth.setup.intro':
		'Create the admin account. It stays as emergency access, even once you sign in with Keycloak.',
	'auth.setup.code': 'Setup code',
	'auth.setup.codeHint': 'Printed to the Filmarr log at start, for example: docker logs filmarr',
	'auth.setup.submit': 'Create account',
	'auth.logout': 'Sign out',

	'auth.noAccess.title': 'No access',
	'auth.noAccess.text':
		'Signing in with {provider} worked, but your account is mapped neither to an admin nor to a reader in Filmarr. Whoever runs Filmarr can change that in the settings, on the Sign-in tab.',
	'auth.noAccess.other': 'Sign in with the local admin account',

	'auth.error.invalid_credentials': 'User name or password is wrong.',
	'auth.error.invalid_setup_code': 'The setup code is wrong.',
	'auth.error.invalid_password': 'The password needs 10 to 256 characters.',
	'auth.error.invalid_username': 'Please enter a valid user name.',
	'auth.error.throttled': 'Too many failed attempts. Please try again in {seconds} seconds.',
	'auth.error.setup_done': 'The admin account is already set up.',
	'auth.error.setup_required': 'The admin account is not set up yet.',
	'auth.error.lockout':
		'With this mapping your own account would no longer be an admin. So the mapping stays as it was.',
	'auth.error.mismatch': 'The passwords do not match.',
	'auth.error.oidc_disabled': 'Sign-in with Keycloak is not set up.',
	'auth.error.oidc_unavailable': 'The sign-in service cannot be reached right now.',
	'auth.error.oidc_state':
		'The sign-in expired or was started in another window. Please try again.',
	'auth.error.oidc_token': 'The answer of the sign-in service was not valid.',
	'auth.error.oidc_forbidden':
		'Your account is mapped neither to an admin nor to a reader in Filmarr.',
	'auth.error.oidc_denied': 'The sign-in was cancelled.',
	'auth.error.oidc_provider': 'The sign-in service reported an error.',
	'auth.error.sign_in_again': 'Nothing was changed: the login is too long ago for this.',
	'auth.signInAgain':
		'Please sign in again for this change: the last login via Keycloak was more than 10 minutes ago. Then repeat the change.',
	'auth.signInAgain.now': 'Sign in again',
	'auth.signInAgain.later': 'Not now',
	'auth.error.unknown': 'That did not work.',

	'security.oidc.title': 'Keycloak (OpenID Connect)',
	'security.oidc.text':
		'The normal way into Filmarr. When setting it up, enter and test it first, then say below who may come in, and switch it on last.',
	'security.oidc.enabled': 'Enable sign-in with Keycloak',
	'security.oidc.noMapping': 'Nobody is mapped yet. Without a mapping nobody gets in via Keycloak.',
	'security.oidc.issuer': 'Issuer URL',
	'security.oidc.issuerHint': 'For Keycloak: https://<host>/realms/<realm>',
	'security.oidc.clientId': 'Client ID',
	'security.oidc.clientSecret': 'Client secret',
	'security.oidc.providerName': 'Name on the sign-in button',
	'security.oidc.usernameClaim': 'Claim for the user name',
	'security.oidc.usernameClaimHint':
		'If the ID token lacks it, Filmarr takes the e-mail address and then the Keycloak ID.',
	'security.oidc.autoRedirect': 'Send the sign-in page straight to Keycloak',
	'security.oidc.autoRedirectHint':
		'The form for the local account stays reachable at /login?local.',
	'security.oidc.logoutAtProvider': 'Also sign out of Keycloak when signing out',
	'security.oidc.logoutAtProviderHint':
		'For this, add the sign-in page of Filmarr to “Valid post logout redirect URIs” of the client in Keycloak (below).',
	'security.oidc.redirectUri': 'Redirect URI, enter it in Keycloak under “Valid redirect URIs”',
	'security.oidc.postLogoutUri':
		'Sign-in page, enter it in Keycloak under “Valid post logout redirect URIs”',
	'security.oidc.addressHint':
		'If these two addresses are wrong, for example behind a reverse proxy, enter the address of Filmarr under General.',
	'security.oidc.addressLink': 'Go to General',

	'security.roles.title': 'Who may come in?',
	'security.roles.text':
		'Only who is mapped here gets in via Keycloak. Everyone else sees “No access”. Admins may do everything. Readers see overview, titles, requests, calendar, activity, interventions, subtitles and statistics but change nothing; they do not see playbacks, cleanup, system or settings. An account that matches an admin row and a reader row is admin. The local account and the API key are always admin. Changes apply at once, also to accounts that are signed in.',
	'security.roles.help':
		'Groups come from the groups claim, roles from realm_access and resource_access. Both have to be in the ID token (switch on “Add to ID token” on the mapper in Keycloak).',
	'security.roles.source': 'Kind',
	'security.roles.source.group': 'Group',
	'security.roles.source.role': 'Keycloak role',
	'security.roles.value': 'Name in Keycloak',
	'security.roles.role': 'Role in Filmarr',
	'security.roles.role.admin': 'Admin',
	'security.roles.role.reader': 'Reader',
	'security.roles.add': 'Add row',
	'security.roles.remove': 'Remove row',
	'security.roles.empty': 'No mapping: nobody gets in via Keycloak.',
	'security.roles.error.value': 'Please enter the name of the group or role.',
	'security.roles.error.duplicate': 'This row exists already.',

	'security.account.title': 'Local admin account',
	'security.account.text':
		'Emergency access with the user name {name}, in case Keycloak cannot be reached.',
	'security.account.current': 'Current password',
	'security.account.new': 'New password',
	'security.account.repeat': 'Repeat new password',
	'security.account.submit': 'Change password',
	'security.account.changed': 'Password changed. All other sessions are signed out.',
	'security.account.oidcHint':
		'You are signed in with {provider} and do not need the current password.',

	'security.apiKey.title': 'API key',
	'security.apiKey.text':
		'For scripts and other services, in the header X-Api-Key. Filmarr shows the key only right after creating it.',
	'security.apiKey.none': 'No API key has been created.',
	'security.apiKey.set': 'An API key exists.',
	'security.apiKey.create': 'Create API key',
	'security.apiKey.replace': 'Create new API key',
	'security.apiKey.replaceConfirm': 'Yes, replace the old one',
	'security.apiKey.replaceHint': 'The current API key stops working afterwards.',
	'security.apiKey.delete': 'Delete API key',
	'security.apiKey.deleteConfirm': 'Yes, delete',
	'security.apiKey.deleteHint': 'Whoever uses the API key no longer gets in afterwards.',
	'security.apiKey.keep': 'Keep',
	'security.apiKey.created': 'New API key. Copy it now, it will not be shown again:',

	'security.sessions.title': 'Sessions',
	'security.sessions.text': 'Signs out every browser except this one.',
	'security.sessions.revoke': 'Sign out everywhere',
	'security.sessions.revoked': 'All other sessions are signed out.'
};

export default messages;
