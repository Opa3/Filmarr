import { apiRequest } from './client.ts';

/**
 * People (FP-22): who is who across Seerr, Jellyfin, the logins and the chat. Shapes follow
 * backend/src/filmarr/api/v1/people.py.
 */

export type AccountKind = 'seerr' | 'jellyfin' | 'login' | 'chat';

export interface PersonAccount {
	kind: AccountKind;
	/** Seerr: the id; Jellyfin: the account id; login: the login name; chat: the name there. */
	key: string;
	/** The name the service shows now, else the one saved with the person. */
	label: string;
	person_id: number | null;
	/** Admin in its service, or in Filmarr for a login. */
	admin: boolean;
	/** The service does not list it (any more). */
	gone: boolean;
	/** Logins: `local` or `oidc`. */
	method: string | null;
	/** Seerr: the Jellyfin account Seerr knows the person by. */
	jellyfin_username: string | null;
}

/**
 * What a person may do through the chat agent while it tells people apart: nothing, search and
 * request (only their own requests), or everything the agent can.
 */
export type HermesAccess = 'none' | 'request' | 'admin';

export interface Person {
	id: number;
	name: string;
	hermes: HermesAccess;
	accounts: PersonAccount[];
}

export type SuggestionReason = 'seerr_jellyfin' | 'email' | 'name';

export interface Suggestion {
	/** Add the accounts to this person; `null`: a new person. */
	person_id: number | null;
	name: string;
	accounts: PersonAccount[];
	reasons: SuggestionReason[];
}

export interface PeoplePage {
	people: Person[];
	/** Every account Filmarr knows of, to choose from. */
	accounts: PersonAccount[];
	suggestions: Suggestion[];
	seerr: { state: 'ok' | 'no_connection' | 'error'; message: string };
	/** "Personen unterscheiden" in the Hermes settings. Off: `hermes` changes nothing. */
	hermes_people: boolean;
}

export interface AccountRef {
	kind: AccountKind;
	key: string;
}

export interface PersonChanges {
	name?: string;
	hermes?: HermesAccess;
	/** Replaces all accounts of the person. */
	accounts?: AccountRef[];
}

const PATH = '/people';

export function getPeople(): Promise<PeoplePage> {
	return apiRequest<PeoplePage>(PATH);
}

export function createPerson(
	name: string,
	accounts: AccountRef[],
	hermes: HermesAccess = 'none'
): Promise<Person> {
	return apiRequest<Person>(PATH, { method: 'POST', json: { name, hermes, accounts } });
}

export function changePerson(id: number, changes: PersonChanges): Promise<Person> {
	return apiRequest<Person>(`${PATH}/${id}`, { method: 'PATCH', json: changes });
}

export function deletePerson(id: number): Promise<void> {
	return apiRequest<void>(`${PATH}/${id}`, { method: 'DELETE' });
}

/** Only kind and key, as the API takes them. */
export function refs(accounts: readonly PersonAccount[]): AccountRef[] {
	return accounts.map(({ kind, key }) => ({ kind, key }));
}
