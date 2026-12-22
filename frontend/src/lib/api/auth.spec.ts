import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	logout,
	oidcErrors,
	oidcLoginUrl,
	redirectFor,
	safeNext,
	saveRoleMappings,
	setup,
	testOidc,
	type AuthStatus
} from './auth.ts';

describe('safeNext', () => {
	it('keeps paths on this site', () => {
		expect(safeNext('/system?tab=logs#jobs')).toBe('/system?tab=logs#jobs');
		expect(safeNext('/settings/security')).toBe('/settings/security');
		expect(safeNext('/logins')).toBe('/logins');
	});

	it.each([
		null,
		undefined,
		'',
		'system',
		'https://evil.test',
		'//evil.test',
		'/\\evil.test',
		'/a\\b',
		'/a\nb',
		'/a\tb',
		'/api/v1/x',
		'/login',
		'/login?next=/system',
		'/login/',
		'/login#x'
	])('falls back to the start page for %j', (value) => {
		expect(safeNext(value)).toBe('/');
	});
});

describe('redirectFor', () => {
	const oidc = { enabled: false, provider_name: 'Keycloak', auto_redirect: false };
	const anonymous: AuthStatus = { authenticated: false, user: null, setup_required: false, oidc };
	const admin: AuthStatus = {
		authenticated: true,
		user: { name: 'mara', method: 'local', role: 'admin' },
		setup_required: false,
		oidc
	};
	const at = (address: string) => new URL(address, 'https://filmarr.example.test');

	it('sends everyone without a login to the login page, which remembers the page', () => {
		expect(redirectFor(anonymous, at('/system?level=ERROR'))).toBe(
			'/login?next=%2Fsystem%3Flevel%3DERROR'
		);
		expect(redirectFor(anonymous, at('/settings/security'))).toBe(
			'/login?next=%2Fsettings%2Fsecurity'
		);
	});

	it('does not remember the start page: that is where a login leads anyway', () => {
		expect(redirectFor(anonymous, at('/'))).toBe('/login');
	});

	it('leaves the login page alone while nobody is logged in', () => {
		expect(redirectFor(anonymous, at('/login'))).toBeNull();
		expect(redirectFor(anonymous, at('/login/'))).toBeNull();
		expect(redirectFor(anonymous, at('/login?error=oidc_forbidden'))).toBeNull();
		expect(redirectFor({ ...anonymous, setup_required: true }, at('/login'))).toBeNull();
	});

	it('leads on from the login page once logged in', () => {
		expect(redirectFor(admin, at('/login?next=%2Fsystem%3Flevel%3DERROR'))).toBe(
			'/system?level=ERROR'
		);
		expect(redirectFor(admin, at('/login'))).toBe('/');
	});

	it('never leads on to another site', () => {
		expect(redirectFor(admin, at('/login?next=https%3A%2F%2Fevil.test'))).toBe('/');
		expect(redirectFor(admin, at('/login?next=%2F%2Fevil.test'))).toBe('/');
	});

	it('lets a logged-in admin stay where they are', () => {
		expect(redirectFor(admin, at('/'))).toBeNull();
		expect(redirectFor(admin, at('/settings/security'))).toBeNull();
	});

	it('sends nobody anywhere while the login state is unknown', () => {
		expect(redirectFor(null, at('/system'))).toBeNull();
		expect(redirectFor(null, at('/login'))).toBeNull();
	});
});

describe('oidcLoginUrl', () => {
	it('carries the page to return to', () => {
		expect(oidcLoginUrl('/system?a=1')).toBe('/api/v1/auth/oidc/login?next=%2Fsystem%3Fa%3D1');
	});
});

describe('oidcErrors', () => {
	it('reads the reasons by field', () => {
		expect(oidcErrors({ detail: { issuer_url: 'must start with http://', n: 3 } })).toEqual({
			issuer_url: 'must start with http://'
		});
	});

	it('finds nothing in other answers', () => {
		expect(oidcErrors({ detail: 'boom' })).toEqual({});
		expect(oidcErrors({ detail: [{ loc: ['body'], msg: 'x' }] })).toEqual({});
		expect(oidcErrors(undefined)).toEqual({});
	});
});

describe('requests', () => {
	afterEach(() => vi.unstubAllGlobals());

	function stubFetch(status: number, body?: unknown) {
		const fetchMock = vi.fn(async () =>
			body === undefined
				? new Response(null, { status })
				: new Response(JSON.stringify(body), { status })
		);
		vi.stubGlobal('fetch', fetchMock);
		return fetchMock;
	}

	it('sets up the admin with the code from the log', async () => {
		const fetchMock = stubFetch(200, { authenticated: true });

		await setup('ABCD-EFGH-JKLM', 'mara', 'a long password');

		expect(fetchMock).toHaveBeenCalledWith(
			'/api/v1/auth/setup',
			expect.objectContaining({
				method: 'POST',
				body: '{"setup_code":"ABCD-EFGH-JKLM","username":"mara","password":"a long password"}'
			})
		);
	});

	it('names the logout page of Keycloak, if there is one', async () => {
		stubFetch(200, { provider_logout_url: 'https://sso.example.test/logout?x=1' });
		expect(await logout()).toBe('https://sso.example.test/logout?x=1');

		stubFetch(200, { provider_logout_url: null });
		expect(await logout()).toBeNull();
	});

	it('tests Keycloak with the values of the form', async () => {
		const fetchMock = stubFetch(200, { ok: true, version: null, instance_name: null, message: '' });

		await testOidc({ issuer_url: 'https://sso.example.test/realms/home' });

		expect(fetchMock).toHaveBeenCalledWith(
			'/api/v1/auth/oidc/test',
			expect.objectContaining({
				method: 'POST',
				body: '{"issuer_url":"https://sso.example.test/realms/home"}'
			})
		);
	});

	it('replaces the mappings as a whole', async () => {
		const mappings = [{ source: 'group' as const, value: 'admins', role: 'admin' as const }];
		const fetchMock = stubFetch(200, mappings);

		expect(await saveRoleMappings(mappings)).toEqual(mappings);
		expect(fetchMock).toHaveBeenCalledWith(
			'/api/v1/auth/roles',
			expect.objectContaining({
				method: 'PUT',
				body: '{"mappings":[{"source":"group","value":"admins","role":"admin"}]}'
			})
		);
	});
});
