import type { AccountKind, PersonAccount } from '#lib/api/people.ts';
import { ApiError } from '#lib/api/client.ts';
import { describeProblem } from '#lib/hermes/problem.ts';
import { t } from '#lib/i18n/index.svelte.ts';

/** The order of the kinds wherever accounts are listed. */
export const KINDS: readonly AccountKind[] = ['seerr', 'jellyfin', 'login', 'chat'];

/** Accounts in the order of their kind, then by name. */
export function sortAccounts(accounts: readonly PersonAccount[]): PersonAccount[] {
	return [...accounts].sort(
		(a, b) =>
			KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind) ||
			a.label.localeCompare(b.label, undefined, { sensitivity: 'base' })
	);
}

export function sameAccount(a: { kind: string; key: string }, b: { kind: string; key: string }) {
	return a.kind === b.kind && a.key === b.key;
}

/** "Seerr: Anna" for lists and messages. */
export function accountName(account: Pick<PersonAccount, 'kind' | 'label'>): string {
	return `${t(`people.kind.${account.kind}`)}: ${account.label}`;
}

/** The small words after the name: admin, how a login comes in, gone. */
export function accountNotes(account: PersonAccount): string[] {
	const notes: string[] = [];
	if (account.kind === 'seerr' && account.jellyfin_username) {
		notes.push(`Jellyfin ${account.jellyfin_username}`);
	}
	if (account.kind === 'login' && (account.method === 'local' || account.method === 'oidc')) {
		notes.push(t(`people.account.${account.method}`));
	}
	if (account.admin) notes.push(t('people.account.admin'));
	if (account.gone) notes.push(t('people.account.gone'));
	return notes;
}

/**
 * A name typed for the chat, as Filmarr keeps it: trimmed and in lower case. `null` if it is
 * empty or has a space.
 */
export function chatName(value: string): string | null {
	const name = value.trim().toLowerCase();
	return name && !/\s/.test(name) ? name : null;
}

/** A chat account that is not saved yet. */
export function chatAccount(name: string): PersonAccount {
	return {
		kind: 'chat',
		key: name,
		label: name,
		person_id: null,
		admin: false,
		gone: false,
		method: null,
		jellyfin_username: null
	};
}

/** What a failed save says: who has the account already, or the backend's own words. */
export function describeSaveProblem(cause: unknown, accounts: readonly PersonAccount[]): string {
	if (cause instanceof ApiError && cause.code) {
		const detail = (cause.detail as { detail?: Record<string, unknown> } | undefined)?.detail;
		if (cause.code === 'account_taken' && detail) {
			const kind = String(detail.kind) as AccountKind;
			const key = String(detail.key);
			const label = accounts.find((item) => item.kind === kind && item.key === key)?.label ?? key;
			return t('people.problem.taken', {
				account: accountName({ kind, label }),
				person: String(detail.person)
			});
		}
		if (cause.code === 'invalid_account' && detail) {
			return t('people.problem.invalid', { message: String(detail.message) });
		}
	}
	return t('people.problem.other', { message: describeProblem(cause) });
}
