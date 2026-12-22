/**
 * Deciding about several interventions at once (the page "Eingriffe"): which answers apply to a
 * selection, what must be confirmed, and how a long run is cut into requests. The same rules
 * stand in `backend/src/filmarr/core/problems/bulk.py`; the backend refuses what is not allowed.
 */
import {
	failureCodes,
	interventionKinds,
	type BulkAction,
	type BulkAnswer,
	type Failure,
	type FailureCode,
	type Intervention,
	type InterventionKind,
	type InterventionOption
} from '#lib/api/interventions.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import { isActive, optionLabel } from './options.ts';

/**
 * The options that need nothing but the click, in the order they are offered. What needs a
 * choice of its own (a release, the files of an import, a subtitle, a reason) stays with the
 * single card.
 */
export const bulkOptions = [
	'retry_import',
	'search',
	'search_subtitles',
	'scan_library',
	'retry_request',
	'approve',
	'check_service',
	'test_indexer',
	'wait',
	'blocklist_search',
	'remove'
] as const satisfies readonly InterventionOption[];
export type BulkOption = (typeof bulkOptions)[number];

/** They take the downloads out of the service and the download client, files included. */
export const destructiveOptions: readonly BulkOption[] = ['blocklist_search', 'remove'];

/** How many interventions one request names (the backend takes 50). */
export const REQUEST_SIZE = 10;

export function isDestructive(action: BulkAction): boolean {
	return (destructiveOptions as readonly string[]).includes(action);
}

/** Putting off, leaving it and opening it again change nothing in a service. */
function reopenable(intervention: Pick<Intervention, 'state' | 'closed_at'>): boolean {
	return (
		intervention.state === 'snoozed' ||
		(intervention.state === 'dismissed' && intervention.closed_at === null)
	);
}

/** Whether a card can be ticked: something can be decided about it right now. */
export function selectable(
	intervention: Pick<Intervention, 'state' | 'working' | 'closed_at'>
): boolean {
	return (isActive(intervention) && !intervention.working) || reopenable(intervention);
}

/** One answer and the selected cards it applies to. */
export interface Choice {
	action: BulkAction;
	ids: number[];
	/** Needs the second click: downloads are taken away. */
	destructive: boolean;
}

/** The answers that apply to at least one of the selected cards, each with the cards it fits. */
export function choicesFor(selected: readonly Intervention[]): Choice[] {
	const choices: Choice[] = [];
	const add = (action: BulkAction, fits: (item: Intervention) => boolean): void => {
		const ids = selected.filter(fits).map((item) => item.id);
		if (ids.length > 0) choices.push({ action, ids, destructive: isDestructive(action) });
	};
	const doable = (item: Intervention): boolean => isActive(item) && !item.working;
	for (const option of bulkOptions) {
		add(option, (item) => doable(item) && item.options.includes(option));
	}
	add('snooze', (item) => item.state === 'open' && !item.working);
	add('dismiss', doable);
	add('reopen', reopenable);
	return choices;
}

/** The label of the button of an answer: the option's own name, or what putting off says. */
export function choiceLabel(action: BulkAction): MessageKey {
	switch (action) {
		case 'snooze':
			return 'interventions.snooze.day';
		case 'dismiss':
			return 'interventions.dismiss';
		case 'reopen':
			return 'interventions.reopen';
		default:
			return optionLabel(action);
	}
}

/** Cards that Radarr or Sonarr cannot match to a film or series: no title, a download. */
export function isUnmatched(intervention: Pick<Intervention, 'title' | 'kind'>): boolean {
	return (
		intervention.title === null &&
		['import_blocked', 'download_failed', 'stalled'].includes(intervention.kind)
	);
}

export function chunk<T>(items: readonly T[], size: number): T[][] {
	const parts: T[][] = [];
	for (let at = 0; at < items.length; at += size) parts.push(items.slice(at, at + size));
	return parts;
}

/** A refusal of the bulk answer, as the page names reasons for a single card. */
export function failureOfAnswer(failed: BulkAnswer['failed'][number]): Failure {
	return {
		code: (failureCodes as readonly string[]).includes(failed.code)
			? (failed.code as FailureCode)
			: null,
		message: failed.message,
		done: failed.done,
		reason: failed.reason
	};
}

/** What the page "Eingriffe" shows besides the view: one kind, or only unknown downloads. */
export interface Filter {
	kind: InterventionKind | null;
	unmatched: boolean;
}

export const noFilter: Filter = { kind: null, unmatched: false };

export function readFilter(params: Pick<URLSearchParams, 'get'>): Filter {
	const kind = params.get('kind') ?? '';
	return {
		kind: (interventionKinds as readonly string[]).includes(kind)
			? (kind as InterventionKind)
			: null,
		unmatched: params.get('unmatched') === '1'
	};
}

/** The parts of the address that stand for the filter. */
export function filterParams(filter: Filter): Record<string, string> {
	return {
		...(filter.kind ? { kind: filter.kind } : {}),
		...(filter.unmatched ? { unmatched: '1' } : {})
	};
}
