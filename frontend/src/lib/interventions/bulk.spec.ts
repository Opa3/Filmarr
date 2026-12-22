import type { Intervention } from '#lib/api/interventions.ts';
import { dictionaries } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import {
	bulkOptions,
	choiceLabel,
	choicesFor,
	chunk,
	failureOfAnswer,
	filterParams,
	isDestructive,
	isUnmatched,
	noFilter,
	readFilter,
	selectable
} from './bulk.ts';

function intervention(overrides: Partial<Intervention> = {}): Intervention {
	return {
		id: 1,
		kind: 'import_blocked',
		state: 'open',
		reason: 'Radarr importiert „Aftersun“ nicht.',
		detail: null,
		data: { service: 'radarr', release: 'Aftersun.2022.1080p.WEB' },
		title: null,
		since: '2026-12-10T10:00:00Z',
		opened_at: '2026-12-10T10:00:00Z',
		closed_at: null,
		snoozed_until: null,
		decided_by: null,
		decided_at: null,
		action: null,
		action_at: null,
		action_error: null,
		working: false,
		progress: null,
		options: ['import', 'other_release', 'remove', 'retry_import', 'blocklist_search'],
		primary: 3,
		advisable: false,
		...overrides
	};
}

describe('what can be applied to many', () => {
	it('names every answer in German and English', () => {
		for (const option of bulkOptions) {
			expect(dictionaries.de[choiceLabel(option)], option).toBeTruthy();
			expect(dictionaries.en[choiceLabel(option)], option).toBeTruthy();
		}
		for (const action of ['snooze', 'dismiss', 'reopen'] as const) {
			expect(dictionaries.en[choiceLabel(action)], action).toBeTruthy();
		}
	});

	it('leaves what needs a choice of its own to the single card', () => {
		for (const option of ['import', 'other_release', 'pick_release', 'pick_subtitles', 'decline']) {
			expect(bulkOptions as readonly string[]).not.toContain(option);
		}
	});

	it('asks again only where downloads are taken away', () => {
		expect(bulkOptions.filter(isDestructive)).toEqual(['blocklist_search', 'remove']);
		expect(isDestructive('dismiss')).toBe(false);
	});
});

describe('choices for a selection', () => {
	it('offer an answer to the cards that have it, and say which they are', () => {
		const choices = choicesFor([
			intervention({ id: 1 }),
			intervention({ id: 2, options: ['retry_import', 'remove'] }),
			intervention({ id: 3, kind: 'not_found', options: ['search', 'pick_release'] })
		]);

		const byAction = Object.fromEntries(choices.map((choice) => [choice.action, choice.ids]));
		expect(byAction.retry_import).toEqual([1, 2]);
		expect(byAction.search).toEqual([3]);
		expect(byAction.remove).toEqual([1, 2]);
		expect(byAction.blocklist_search).toEqual([1]);
		expect(byAction.dismiss).toEqual([1, 2, 3]);
		expect(byAction.snooze).toEqual([1, 2, 3]);
		// Nothing is put off yet, nothing to open again; and "import" is not offered for many.
		expect(byAction.reopen).toBeUndefined();
		expect(byAction.import).toBeUndefined();
		expect(byAction.pick_release).toBeUndefined();
	});

	it('mark the ones that take downloads away', () => {
		const choices = choicesFor([intervention()]);

		expect(choices.filter((choice) => choice.destructive).map((choice) => choice.action)).toEqual([
			'blocklist_search',
			'remove'
		]);
	});

	it('open a put off card again, not put it off a second time', () => {
		const choices = choicesFor([
			intervention({ id: 1, state: 'snoozed', snoozed_until: '2026-12-20T00:00:00Z' })
		]);

		const actions = choices.map((choice) => choice.action);
		expect(actions).toContain('reopen');
		expect(actions).toContain('dismiss');
		expect(actions).not.toContain('snooze');
	});

	it('leave out a card whose answer is being carried out', () => {
		expect(choicesFor([intervention({ working: true })])).toEqual([]);
		expect(selectable(intervention({ working: true }))).toBe(false);
	});
});

describe('which cards can be ticked', () => {
	it('are those that wait, and the ones left alone that can still be opened again', () => {
		expect(selectable(intervention())).toBe(true);
		expect(selectable(intervention({ state: 'snoozed' }))).toBe(true);
		expect(selectable(intervention({ state: 'dismissed' }))).toBe(true);
		expect(
			selectable(intervention({ state: 'dismissed', closed_at: '2026-12-11T00:00:00Z' }))
		).toBe(false);
		expect(selectable(intervention({ state: 'resolved', closed_at: '2026-12-11T00:00:00Z' }))).toBe(
			false
		);
	});

	it('call a download without a title unknown, a service or a request not', () => {
		expect(isUnmatched(intervention())).toBe(true);
		expect(isUnmatched(intervention({ kind: 'service' }))).toBe(false);
		expect(isUnmatched(intervention({ kind: 'approval' }))).toBe(false);
		expect(
			isUnmatched(
				intervention({
					title: {
						id: 5,
						name: 'Aftersun'
					} as Intervention['title']
				})
			)
		).toBe(false);
	});
});

describe('a long run', () => {
	it('is cut into requests of the size asked', () => {
		expect(chunk([1, 2, 3, 4, 5], 2)).toEqual([[1, 2], [3, 4], [5]]);
		expect(chunk([], 3)).toEqual([]);
	});

	it('reports why a card did not go as a single card would', () => {
		const failure = failureOfAnswer({
			id: 4,
			code: 'closed',
			message: 'intervention 4 is resolved',
			done: null,
			reason: null
		});
		const other = failureOfAnswer({
			id: 5,
			code: 'something_new',
			message: 'x',
			done: null,
			reason: null
		});

		expect(failure.code).toBe('closed');
		expect(other.code).toBeNull();
	});
});

describe('the filter in the address', () => {
	it('is read from it and written back', () => {
		const filter = readFilter(new URLSearchParams('kind=import_blocked&unmatched=1'));

		expect(filter).toEqual({ kind: 'import_blocked', unmatched: true });
		expect(filterParams(filter)).toEqual({ kind: 'import_blocked', unmatched: '1' });
	});

	it('is none without it, and ignores a kind that does not exist', () => {
		expect(readFilter(new URLSearchParams(''))).toEqual(noFilter);
		expect(readFilter(new URLSearchParams('kind=explode'))).toEqual(noFilter);
		expect(filterParams(noFilter)).toEqual({});
	});
});
