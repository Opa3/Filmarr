/**
 * Interventions (FP-14): what waits for a person, why, and what can be done about it
 * (backend/src/filmarr/api/v1/problems.py, docs/eingriffe.md). The backend calls them
 * "problems"; this file is named otherwise because `problems.ts` reads error bodies.
 */
import { ApiError, apiRequest } from './client.ts';
import type { Title } from './titles.ts';

export const interventionKinds = [
	'import_blocked',
	'download_failed',
	'stalled',
	'not_found',
	'approval',
	'request_failed',
	'not_in_jellyfin',
	'subtitles_missing',
	'report',
	'service'
] as const;
export type InterventionKind = (typeof interventionKinds)[number];

/** `watching` never leaves the backend: a cause that is not old enough yet. */
export type InterventionState = 'open' | 'snoozed' | 'resolved' | 'dismissed';

export const interventionOptions = [
	'import',
	'retry_import',
	'other_release',
	'blocklist_search',
	'remove',
	'wait',
	'search',
	'replace_file',
	'pick_release',
	'approve',
	'decline',
	'retry_request',
	'scan_library',
	'search_subtitles',
	'pick_subtitles',
	'resolve_issue',
	'comment',
	'check_service',
	'test_indexer'
] as const;
export type InterventionOption = (typeof interventionOptions)[number];

export interface ScanProgress {
	/** Asked for, running in Jellyfin, Filmarr reads what it brought, or all of it is over. */
	phase: 'starting' | 'running' | 'reading' | 'over';
	/** 0 to 1 while it runs, if Jellyfin says so. */
	share: number | null;
	finished_at: string | null;
	/** Once it is finished: it went through to the end. */
	ok: boolean | null;
}

export interface Intervention {
	id: number;
	kind: InterventionKind;
	state: InterventionState;
	/** Why, in one sentence, in the language asked for. */
	reason: string;
	/** The service's own words. */
	detail: string | null;
	/** What the cause is about: `service`, `release`, `seasons`, `subject`, `progress`, ... */
	data: Record<string, unknown>;
	title: Title | null;
	/** When the cause began. */
	since: string;
	opened_at: string | null;
	closed_at: string | null;
	snoozed_until: string | null;
	/** `user:<login>`, `hermes`. */
	decided_by: string | null;
	decided_at: string | null;
	/** The option carried out last. */
	action: InterventionOption | null;
	action_at: string | null;
	/** Why that option failed, in the service's words. */
	action_error: string | null;
	/** An option was carried out a moment ago and the services are on it. */
	working: boolean;
	/** The scan of Jellyfin this intervention asked for, as far as Jellyfin says. */
	progress: ScanProgress | null;
	/** In the order to show them: the first `primary` as buttons, the rest behind "more". */
	options: InterventionOption[];
	primary: number;
	/** The choice is not obvious: the card may offer "Rat der KI" (when the switch is on). */
	advisable: boolean;
}

export interface InterventionPage {
	items: Intervention[];
	total: number;
	limit: number;
	offset: number;
}

export interface InterventionSummary {
	open: number;
	snoozed: number;
	/** Open ones by kind. */
	by_kind: Partial<Record<InterventionKind, number>>;
	/** Open ones about a download Radarr or Sonarr cannot match to a film or series. */
	unmatched: number;
}

export interface InterventionQuery {
	/** Left out: open and put off ones. */
	states?: readonly InterventionState[];
	kinds?: readonly InterventionKind[];
	titleId?: number;
	/** Only downloads Radarr or Sonarr cannot match to a film or series. */
	unmatched?: boolean;
	limit?: number;
	offset?: number;
	lang?: string;
}

export function interventionSearch(query: InterventionQuery): string {
	const params = new URLSearchParams();
	for (const state of query.states ?? []) params.append('state', state);
	for (const kind of query.kinds ?? []) params.append('kind', kind);
	if (query.titleId !== undefined) params.set('title_id', String(query.titleId));
	if (query.unmatched) params.set('unmatched', 'true');
	if (query.limit !== undefined) params.set('limit', String(query.limit));
	if (query.offset) params.set('offset', String(query.offset));
	if (query.lang) params.set('lang', query.lang);
	const text = params.toString();
	return text ? `?${text}` : '';
}

function language(lang?: string): string {
	return lang ? `?lang=${encodeURIComponent(lang)}` : '';
}

/** The longest waiting first; closed ones: the latest first. */
export function listInterventions(query: InterventionQuery = {}): Promise<InterventionPage> {
	return apiRequest<InterventionPage>(`/problems${interventionSearch(query)}`);
}

export function getInterventionSummary(): Promise<InterventionSummary> {
	return apiRequest<InterventionSummary>('/problems/summary');
}

/** Look for interventions now, in Filmarr's copy and at the services. */
export function detectInterventions(): Promise<{ queued: boolean }> {
	return apiRequest<{ queued: boolean }>('/problems/detect', { method: 'POST' });
}

/** Put it off: it comes back after `hours` if the cause is still there. */
export function snoozeIntervention(
	id: number,
	hours: number,
	lang?: string
): Promise<Intervention> {
	return apiRequest<Intervention>(`/problems/${id}/snooze${language(lang)}`, {
		method: 'POST',
		json: { hours }
	});
}

/** Leave it: not shown again while this cause lasts. */
export function dismissIntervention(id: number, lang?: string): Promise<Intervention> {
	return apiRequest<Intervention>(`/problems/${id}/dismiss${language(lang)}`, { method: 'POST' });
}

/** Take back putting it off or leaving it. */
export function reopenIntervention(id: number, lang?: string): Promise<Intervention> {
	return apiRequest<Intervention>(`/problems/${id}/reopen${language(lang)}`, { method: 'POST' });
}

/** One hit of the interactive search. */
export interface ReleaseHit {
	/** For `release_id`: valid for 30 minutes. */
	id: string;
	title: string;
	indexer: string | null;
	protocol: string;
	size_bytes: number;
	age_hours: number | null;
	seeders: number | null;
	leechers: number | null;
	quality: string | null;
	languages: string[];
	custom_formats: string[];
	custom_format_score: number;
	/** The service would take it on its own. */
	approved: boolean;
	/** Why it would not, in its own words. */
	rejections: string[];
	/** `false`: the service refuses to load it even on request. */
	download_allowed: boolean;
	season_number: number | null;
	episode_numbers: number[];
	full_season: boolean;
}

export interface ReleaseList {
	releases: ReleaseHit[];
	/** Downloads of the title that are removed and blocked before the chosen one loads. */
	replaces: string[];
	/** Series: the season searched, and the seasons of the intervention. */
	season: number | null;
	seasons: number[];
}

/** Searches the indexers now; takes a while. */
export function searchReleases(id: number, season?: number): Promise<ReleaseList> {
	const query = season === undefined ? '' : `?season=${season}`;
	return apiRequest<ReleaseList>(`/problems/${id}/releases${query}`);
}

export interface ImportFile {
	name: string;
	size_bytes: number;
	quality: string | null;
	/** The film, or episodes like `S01E02`. */
	target: string | null;
	/** Why the service did not import it itself. */
	rejections: string[];
	/** Taken by "import". */
	chosen: boolean;
	/** Files of the film or of its episodes that the import replaces. */
	replaces: { quality: string | null; size_bytes: number }[];
}

export function previewImport(id: number): Promise<ImportFile[]> {
	return apiRequest<ImportFile[]>(`/problems/${id}/import`);
}

/** What "delete and search again" would delete and block now. */
export interface Replacement {
	/** `null`: there is no file, only the search is left. */
	file: {
		/** For `file_id`: only this file is deleted. */
		id: number;
		name: string | null;
		quality: string | null;
		size_bytes: number;
		/** Every episode in the file (`S01E02`); empty for a film. */
		episodes: string[];
	} | null;
	/** The release the file came from. `null`: the service does not know it any more. */
	release: string | null;
	/** The release goes on the blocklist; `false` with a `release`: it is on it already. */
	blocks: boolean;
}

export function previewReplacement(id: number): Promise<Replacement> {
	return apiRequest<Replacement>(`/problems/${id}/replace`);
}

export interface SubtitleHit {
	/** For `subtitle_id`: valid for 30 minutes. */
	id: string;
	provider: string;
	language: string;
	score: number;
	release_names: string[];
	uploader: string | null;
	matches: string[];
	misses: string[];
}

/** Asks the subtitle providers now; takes a while. */
export function searchSubtitles(id: number): Promise<SubtitleHit[]> {
	return apiRequest<SubtitleHit[]>(`/problems/${id}/subtitles`);
}

export interface ActionChoice {
	release_id?: string;
	subtitle_id?: string;
	/** `decline`: why, for Filmarr's history. */
	reason?: string;
	/** `comment`: the answer to the report, sent to Seerr. */
	comment?: string;
	/** `replace_file`: `file.id` of `previewReplacement`; `null` when it found none. */
	file_id?: number | null;
}

export interface ActionResult {
	/** `false`: carried out, but the answer is bad news (a test failed). */
	ok: boolean;
	/** In English, for the logs. */
	message: string;
	intervention: Intervention;
}

/** Carry out one option in the service. */
export async function runOption(
	id: number,
	option: InterventionOption,
	choice: ActionChoice = {},
	lang?: string
): Promise<ActionResult> {
	const found = await apiRequest<{ ok: boolean; message: string; problem: Intervention }>(
		`/problems/${id}/actions/${option}${language(lang)}`,
		{ method: 'POST', json: choice }
	);
	return { ok: found.ok, message: found.message, intervention: found.problem };
}

/** What can be decided about several interventions at once (`core/problems/bulk.py`). */
export type BulkAction =
	| 'snooze'
	| 'dismiss'
	| 'reopen'
	| 'retry_import'
	| 'blocklist_search'
	| 'remove'
	| 'wait'
	| 'search'
	| 'approve'
	| 'retry_request'
	| 'scan_library'
	| 'search_subtitles'
	| 'check_service'
	| 'test_indexer';

export interface BulkRequest {
	/** At most 50. */
	ids: number[];
	action: BulkAction;
	/** `snooze`: for how many hours. */
	hours?: number;
	/** Required for `remove` and `blocklist_search`: downloads are taken away, files included. */
	confirm?: boolean;
}

export interface BulkAnswer {
	done: { id: number; ok: boolean; message: string }[];
	failed: {
		id: number;
		code: string;
		message: string;
		done: string | null;
		reason: string | null;
	}[];
}

/** One answer for several interventions; each goes on its own and is reported on its own. */
export function decideMany(request: BulkRequest): Promise<BulkAnswer> {
	return apiRequest<BulkAnswer>('/problems/bulk', { method: 'POST', json: request });
}

export const failureCodes = [
	'unknown_problem',
	'closed',
	'not_offered',
	'invalid',
	'expired',
	'changed',
	'not_allowed',
	'no_connection',
	'gone',
	'nothing_to_import',
	'refused',
	'csrf',
	'auth',
	'unreachable',
	'confirm_required'
] as const;
export type FailureCode = (typeof failureCodes)[number];

/** Why a decision did not go through; `code` `null`: the server was not reached or said more. */
export interface Failure {
	code: FailureCode | null;
	/** What the service or Filmarr said, in English. */
	message: string | null;
	/**
	 * What was done before it failed. `removed`: the old download is already removed and blocked,
	 * the new one did not come. `file_deleted`: the file is gone, the search did not start.
	 */
	done: string | null;
	/** Seerr's reason for a refusal. */
	reason: string | null;
}

export function failureOf(error: unknown): Failure {
	const none: Failure = { code: null, message: null, done: null, reason: null };
	if (!(error instanceof ApiError)) return none;
	const detail = (error.detail as { detail?: unknown } | undefined)?.detail;
	if (typeof detail !== 'object' || detail === null) return none;
	const { code, message, done, reason } = detail as Record<string, unknown>;
	return {
		code: failureCodes.includes(code as FailureCode) ? (code as FailureCode) : null,
		message: typeof message === 'string' ? message : null,
		done: typeof done === 'string' ? done : null,
		reason: typeof reason === 'string' ? reason : null
	};
}
