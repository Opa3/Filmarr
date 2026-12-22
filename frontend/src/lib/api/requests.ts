/**
 * The requests of Seerr with the titles they are for (FP-11.9), and deciding a waiting one
 * (FP-12.4). Seerr decides; Filmarr asks it and keeps the reason of a decline in its history.
 */
import { ApiError, apiRequest } from './client.ts';
import type { RequestStatus, Title, TitleKind, TitleRequest } from './titles.ts';

/** `waiting`: on a person; `working`: approved, on its way; `there`: in Jellyfin. */
export const requestFilters = ['all', 'waiting', 'working', 'there', 'problem'] as const;
export type RequestFilter = (typeof requestFilters)[number];

export interface RequestEntry extends TitleRequest {
	/** The title with its status, progress, problem and Jellyfin link. */
	title: Title;
}

export interface RequestPage {
	items: RequestEntry[];
	total: number;
	limit: number;
	offset: number;
}

export interface RequestQuery {
	only?: RequestFilter;
	kind?: TitleKind;
	requestedBy?: string;
	limit?: number;
	offset?: number;
}

export function requestSearch(query: RequestQuery): string {
	const params = new URLSearchParams();
	if (query.only && query.only !== 'all') params.set('only', query.only);
	if (query.kind) params.set('kind', query.kind);
	if (query.requestedBy) params.set('requested_by', query.requestedBy);
	if (query.limit !== undefined) params.set('limit', String(query.limit));
	if (query.offset) params.set('offset', String(query.offset));
	const text = params.toString();
	return text ? `?${text}` : '';
}

/** Newest first. */
export function listRequests(query: RequestQuery = {}): Promise<RequestPage> {
	return apiRequest<RequestPage>(`/requests${requestSearch(query)}`);
}

export interface Decision {
	id: number;
	/** What Seerr says now. */
	status: RequestStatus | string;
}

export function approveRequest(id: number): Promise<Decision> {
	return apiRequest<Decision>(`/requests/${id}/approve`, { method: 'POST' });
}

/** The reason goes into Filmarr's history; Seerr keeps none. */
export function declineRequest(id: number, reason: string): Promise<Decision> {
	const text = reason.trim();
	return apiRequest<Decision>(`/requests/${id}/decline`, {
		method: 'POST',
		json: text ? { reason: text } : {}
	});
}

/**
 * Why a decision did not go through (api/v1/request_decisions.py): `csrf` Seerr's CSRF
 * protection lets no other program change anything, `refused` Seerr said no (mostly: the
 * request no longer waits), `unreachable` no answer, `null` the server was not reached.
 */
export type DecisionCode =
	'unknown_request' | 'gone' | 'no_seerr' | 'refused' | 'csrf' | 'auth' | 'unreachable';

const decisionCodes: readonly DecisionCode[] = [
	'unknown_request',
	'gone',
	'no_seerr',
	'refused',
	'csrf',
	'auth',
	'unreachable'
];

export interface DecisionProblem {
	code: DecisionCode | null;
	/** What Seerr said, in English. */
	message: string | null;
	/** With `refused`: why, such as `wrong_state` (the request no longer waits). */
	reason: string | null;
}

export function decisionProblem(error: unknown): DecisionProblem {
	if (!(error instanceof ApiError)) return { code: null, message: null, reason: null };
	const detail = (error.detail as { detail?: unknown } | undefined)?.detail;
	if (typeof detail !== 'object' || detail === null) {
		return { code: null, message: typeof detail === 'string' ? detail : null, reason: null };
	}
	const { code, message, reason } = detail as {
		code?: unknown;
		message?: unknown;
		reason?: unknown;
	};
	return {
		code: decisionCodes.includes(code as DecisionCode) ? (code as DecisionCode) : null,
		message: typeof message === 'string' ? message : null,
		reason: typeof reason === 'string' ? reason : null
	};
}
