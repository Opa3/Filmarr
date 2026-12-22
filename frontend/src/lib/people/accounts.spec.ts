import type { PersonAccount } from '#lib/api/people.ts';
import { ApiError } from '#lib/api/client.ts';
import { i18n } from '#lib/i18n/index.svelte.ts';
import { beforeEach, describe, expect, it } from 'vitest';
import {
	accountName,
	accountNotes,
	chatAccount,
	chatName,
	describeSaveProblem,
	sortAccounts
} from './accounts.ts';

function account(
	kind: PersonAccount['kind'],
	key: string,
	label: string,
	extra = {}
): PersonAccount {
	return { ...chatAccount(key), kind, label, ...extra };
}

beforeEach(() => {
	i18n.locale = 'de';
});

describe('sortAccounts', () => {
	it('puts Seerr first, the chat last, and sorts by name inside a kind', () => {
		const sorted = sortAccounts([
			account('chat', '@a:x', '@a:x'),
			account('login', 'mara', 'Mara'),
			account('jellyfin', 'b', 'Ben'),
			account('jellyfin', 'a', 'anna'),
			account('seerr', '7', 'mara')
		]);

		expect(sorted.map((item) => item.label)).toEqual(['mara', 'anna', 'Ben', 'Mara', '@a:x']);
	});
});

describe('accountName and accountNotes', () => {
	it('names the kind and says what is special', () => {
		expect(accountName({ kind: 'login', label: 'Mara' })).toBe('Anmeldung: Mara');
		expect(
			accountNotes(account('seerr', '7', 'mara', { jellyfin_username: 'mara', admin: true }))
		).toEqual(['Jellyfin mara', 'Admin']);
		expect(accountNotes(account('login', 'mara', 'Mara', { method: 'oidc' }))).toEqual([
			'Keycloak'
		]);
		expect(accountNotes(account('jellyfin', 'a', 'Anna', { gone: true }))).toEqual([
			'nicht mehr da'
		]);
	});
});

describe('chatName', () => {
	it('keeps a name in lower case and refuses empty ones and spaces', () => {
		expect(chatName('  @Anna:Example.org ')).toBe('@anna:example.org');
		expect(chatName('   ')).toBeNull();
		expect(chatName('Anna B')).toBeNull();
	});
});

describe('describeSaveProblem', () => {
	it('names the person who has the account already', () => {
		const cause = new ApiError(409, {
			detail: { code: 'account_taken', kind: 'seerr', key: '7', person: 'Mara', person_id: 1 }
		});

		expect(describeSaveProblem(cause, [account('seerr', '7', 'mara')])).toBe(
			'Seerr: mara gehört schon zu Mara.'
		);
	});
});
