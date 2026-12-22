import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	accountLabel,
	createHermesToken,
	deleteHermesToken,
	getSeerrAccounts,
	setSeerrAccount,
	type SeerrAccount
} from './hermes.ts';

describe('accountLabel', () => {
	const account: SeerrAccount = {
		id: 7,
		display_name: 'Mara',
		jellyfin_username: 'mara',
		is_admin: false,
		can_request: true
	};

	it('adds the Jellyfin name when it differs', () => {
		expect(accountLabel(account)).toBe('Mara (mara)');
	});

	it('shows a name once', () => {
		expect(accountLabel({ ...account, jellyfin_username: 'Mara' })).toBe('Mara');
		expect(accountLabel({ ...account, jellyfin_username: null })).toBe('Mara');
	});
});

describe('the Hermes API', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('makes and deletes the token, lists the accounts and saves the chosen one', async () => {
		const answers = [
			new Response(JSON.stringify({ token: 'new-token' }), { status: 201 }),
			new Response(null, { status: 204 }),
			new Response(JSON.stringify({ state: 'ok', message: '', accounts: [] })),
			new Response(JSON.stringify({ enabled: false, seerr_user_id: 7, language: 'de' }))
		];
		const fetchMock = vi.fn<typeof fetch>(async () => answers.shift() as Response);
		vi.stubGlobal('fetch', fetchMock);

		expect(await createHermesToken()).toBe('new-token');
		await deleteHermesToken();
		expect((await getSeerrAccounts()).state).toBe('ok');
		expect((await setSeerrAccount(7)).seerr_user_id).toBe(7);

		expect(fetchMock.mock.calls.map(([path, init]) => [path, init?.method])).toEqual([
			['/api/v1/hermes/token', 'POST'],
			['/api/v1/hermes/token', 'DELETE'],
			['/api/v1/hermes/seerr-accounts', 'GET'],
			['/api/v1/settings/hermes', 'PATCH']
		]);
		expect(fetchMock).toHaveBeenLastCalledWith(
			'/api/v1/settings/hermes',
			expect.objectContaining({ body: '{"seerr_user_id":7}' })
		);
	});
});
