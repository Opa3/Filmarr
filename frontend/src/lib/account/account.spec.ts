import type { Account } from '#lib/api/account.ts';
import type { UserInfo } from '#lib/api/auth.ts';
import { ApiError } from '#lib/api/client.ts';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
	getAccount: vi.fn<() => Promise<Account>>(),
	addSeen: vi.fn<(hints: string[]) => Promise<Account>>()
}));
vi.mock('#lib/api/account.ts', () => api);

const { accountSettled, hasSeen, loadAccount, markSeen, whenSettled } =
	await import('./account.svelte.ts');

let next = 0;
/** A fresh login per test: the module keeps who is logged in. */
function person(): UserInfo {
	next += 1;
	return { name: `person-${next}`, method: 'local', role: 'admin' };
}

function account(user: UserInfo, seen: Account['seen']): Account {
	return { name: user.name, seen, stored: true };
}

beforeEach(() => {
	api.getAccount.mockReset();
	api.addSeen.mockReset();
	api.addSeen.mockImplementation(async () => ({ name: '', seen: [], stored: true }));
});

describe('account', () => {
	it('knows what the account has seen once it answered', async () => {
		const user = person();
		api.getAccount.mockResolvedValue(account(user, ['setup']));

		const loaded = loadAccount(user);
		expect(accountSettled(user)).toBe(false);
		await loaded;

		expect(accountSettled(user)).toBe(true);
		expect(hasSeen('setup', user)).toBe(true);
		expect(api.getAccount).toHaveBeenCalledTimes(1);
	});

	it('asks the account once per login', async () => {
		const user = person();
		api.getAccount.mockResolvedValue(account(user, []));

		await loadAccount(user);
		await loadAccount(user);

		expect(api.getAccount).toHaveBeenCalledTimes(1);
		expect(hasSeen('setup', user)).toBe(false);
	});

	it('hands what was seen to the account and keeps it when the account cannot be told', async () => {
		const user = person();
		api.getAccount.mockResolvedValue(account(user, []));
		api.addSeen.mockRejectedValue(new ApiError(409));
		await loadAccount(user);

		markSeen('setup', user);

		expect(api.addSeen).toHaveBeenCalledWith(['setup']);
		expect(hasSeen('setup', user)).toBe(true);
	});

	it('keeps what was seen while the account was still answering', async () => {
		const user = person();
		let answer: (value: Account) => void = () => {};
		api.getAccount.mockReturnValue(new Promise((resolve) => (answer = resolve)));

		const loaded = loadAccount(user);
		markSeen('setup', user);
		answer(account(user, []));
		await loaded;

		expect(hasSeen('setup', user)).toBe(true);
	});

	it('settles without an answer and then knows of nothing seen', async () => {
		const user = person();
		api.getAccount.mockRejectedValue(new ApiError(null));

		await loadAccount(user);
		await whenSettled(user);

		expect(accountSettled(user)).toBe(true);
		expect(hasSeen('setup', user)).toBe(false);
	});

	it('forgets the person who logged out', async () => {
		const user = person();
		api.getAccount.mockResolvedValue(account(user, ['setup']));
		await loadAccount(user);

		await loadAccount(null);

		expect(hasSeen('setup', user)).toBe(false);
		expect(accountSettled(user)).toBe(false);
	});
});
