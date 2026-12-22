/**
 * Suggestions of films and series (FP-23.1, backend/src/filmarr/api/v1/suggestions.py,
 * docs/ki.md): ask the model, poll the task (`getAiTask` in ai.ts), request one with a click.
 */
import { apiRequest } from './client.ts';
import type { AiTask } from './ai.ts';

/** `new`: something to ask for. `library`: something that is in Jellyfin already. */
export type Scope = 'new' | 'library';
export type Kind = 'movie' | 'series';

export interface SuggestionsAsk {
	scope: Scope;
	/** Whose taste as a person of `/people`; `null`: everyone's. Not together with `user_id`. */
	person_id: number | null;
	/** Or as an account of Jellyfin (`user_id` of `/playback/people`), no person needed. */
	user_id: string | null;
	/** Only films or only series; `null`: both. */
	kind: Kind | null;
	/** What they would like, in their own words (at most 500 characters). */
	wish: string;
}

export interface Suggestion {
	kind: Kind;
	tmdb_id: number | null;
	title: string;
	year: number | null;
	overview: string;
	/** Why, in German. */
	reason: string;
	/** Titles of the history it follows from. */
	based_on: string[];
	/** The title in Filmarr: only for what is in the library. */
	title_id: number | null;
	state: 'new' | 'available';
}

export interface SuggestionRun {
	scope: Scope;
	/** Whose taste: the name of the person, else of the account; `null`: everyone's. */
	person: string | null;
	/** The person in Filmarr the taste belongs to, if there is one: a request goes out in their name. */
	person_id: number | null;
	wish: string;
	/** What the model took the request to be. */
	understood: string;
	/** How many watched titles the model saw. */
	history: number;
	/** How many audiobooks of AudioARR the model saw as well (0 while that is off). */
	audiobooks: number;
	items: Suggestion[];
	/** What the model named and Filmarr did not show. */
	left_out: number;
}

export type SuggestionTask = AiTask<SuggestionRun>;

export const MAX_WISH = 500;

export function askSuggestions(body: SuggestionsAsk): Promise<SuggestionTask> {
	return apiRequest<SuggestionTask>('/suggestions', { method: 'POST', json: body });
}

export interface Requested {
	/** `requested`, `available`, `already_requested` or `nothing_to_request`. */
	result: 'requested' | 'available' | 'already_requested' | 'nothing_to_request';
	title: string;
	year: number | null;
	request_id: number | null;
	/** Why the request still waits for approval in Seerr, if the approval failed. */
	waiting: string | null;
}

export function requestSuggested(
	kind: Kind,
	tmdbId: number,
	personId: number | null
): Promise<Requested> {
	return apiRequest<Requested>('/suggestions/request', {
		method: 'POST',
		json: { kind, tmdb_id: tmdbId, person_id: personId }
	});
}
