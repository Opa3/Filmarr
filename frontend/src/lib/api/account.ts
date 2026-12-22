import { apiRequest } from './client.ts';

/**
 * The account of the person logged in: what they have seen of the introduction. Shapes follow
 * backend/src/filmarr/api/v1/account.py; docs/einfuehrung.md says what the parts are.
 */

/** A part of the introduction: `setup` is the setup assistant, `tour` the tour of the pages. */
export type Hint = 'setup' | 'tour';

export interface Account {
	name: string;
	/** What the person has seen or put aside. */
	seen: Hint[];
	/** `false`: a login without an account (the API key); nothing is kept for it. */
	stored: boolean;
}

export function getAccount(): Promise<Account> {
	return apiRequest<Account>('/account');
}

/** Remember that the person has seen these parts. Adds only. */
export function addSeen(hints: Hint[]): Promise<Account> {
	return apiRequest<Account>('/account/seen', { method: 'POST', json: { hints } });
}
