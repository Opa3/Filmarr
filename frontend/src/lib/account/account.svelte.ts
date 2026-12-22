import { addSeen, getAccount, type Hint } from '#lib/api/account.ts';
import type { UserInfo } from '#lib/api/auth.ts';

/*
 * What the person logged in has seen of the introduction (docs/einfuehrung.md), kept at their
 * account so that it does not come back in another browser or on another device. The account
 * is read once per login; a part seen since then counts at once, also when the account cannot
 * be told (no answer, or the API key, which has no account).
 */

type Who = UserInfo | null | undefined;

const known = $state<{ login: string | null; settled: boolean; seen: Hint[] }>({
	login: null,
	settled: false,
	seen: []
});
let loading: Promise<void> | null = null;

async function read(login: string): Promise<void> {
	try {
		const account = await getAccount();
		if (known.login !== login) return;
		// What was seen while the answer was on its way stays seen.
		known.seen = [...new Set([...known.seen, ...account.seen])];
	} catch {
		// Without an answer, nothing counts as seen: the introduction may show once more.
	}
}

/**
 * Read the account of the person logged in, once per login (`null`: nobody is, what was known
 * goes). Settled once the account answered or could not be reached.
 */
export function loadAccount(user: Who): Promise<void> {
	const login = user?.name ?? null;
	if (login !== known.login) {
		known.login = login;
		known.settled = false;
		known.seen = [];
		loading = null;
	}
	if (login === null) return Promise.resolve();
	loading ??= read(login).finally(() => {
		if (known.login === login) known.settled = true;
	});
	return loading;
}

/** Whether the account of `user` was asked (or could not be): what it says is known. */
export function accountSettled(user: Who): boolean {
	return !!user && known.login === user.name && known.settled;
}

/** Resolves once the account of `user` was asked (or could not be). */
export function whenSettled(user: Who): Promise<void> {
	return user && known.login === user.name && loading ? loading : Promise.resolve();
}

/** Whether `user` has seen `hint`. */
export function hasSeen(hint: Hint, user: Who): boolean {
	return !!user && known.login === user.name && known.seen.includes(hint);
}

/** `user` has seen `hint`: counts at once and goes to the account, for good. */
export function markSeen(hint: Hint, user: Who): void {
	if (!user || known.login !== user.name) return;
	if (!known.seen.includes(hint)) known.seen = [...known.seen, hint];
	// No account (the API key) or no answer: it counts until the page is loaded again.
	void addSeen([hint]).catch(() => {});
}
