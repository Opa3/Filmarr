import { ApiError } from '#lib/api/client.ts';
import { failureOf, type Intervention } from '#lib/api/interventions.ts';
import { dictionaries } from '#lib/i18n/translate.ts';
import { failureCodes, interventionKinds, interventionOptions } from '#lib/api/interventions.ts';
import { describe, expect, it } from 'vitest';
import {
	confirmLabel,
	confirmText,
	failureText,
	isActive,
	isLead,
	kindLabel,
	optionHint,
	optionLabel,
	personOf,
	readShowing,
	releaseOf,
	replaceIn,
	serviceOf,
	splitOptions,
	statesOf,
	stepOf
} from './options.ts';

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
		advisable: true,
		...overrides
	};
}

describe('labels', () => {
	it('name every kind and option in German and English, with a hint for each option', () => {
		for (const kind of interventionKinds) {
			expect(dictionaries.de[kindLabel(kind)], kind).toBeTruthy();
			expect(dictionaries.en[kindLabel(kind)], kind).toBeTruthy();
		}
		for (const option of interventionOptions) {
			expect(dictionaries.de[optionLabel(option)], option).toBeTruthy();
			expect(dictionaries.en[optionHint(option)], option).toBeTruthy();
		}
	});
});

describe('splitOptions', () => {
	it('shows the first ones as buttons and puts the rest behind "more"', () => {
		expect(splitOptions(intervention())).toEqual({
			shown: ['import', 'other_release', 'remove'],
			more: ['retry_import', 'blocklist_search']
		});
		expect(splitOptions(intervention({ options: ['scan_library'] }))).toEqual({
			shown: ['scan_library'],
			more: []
		});
	});
});

describe('isLead', () => {
	it('never makes removing a download the main button', () => {
		expect(isLead('remove')).toBe(false);
		expect(isLead('replace_file')).toBe(false);
		expect(isLead('blocklist_search')).toBe(true);
		expect(isLead('import')).toBe(true);
	});
});

describe('stepOf', () => {
	it('asks first where an option needs a choice or removes a download', () => {
		expect(stepOf('other_release')).toBe('releases');
		expect(stepOf('pick_release')).toBe('releases');
		expect(stepOf('import')).toBe('import');
		expect(stepOf('replace_file')).toBe('replace');
		expect(stepOf('pick_subtitles')).toBe('subtitles');
		expect(stepOf('decline')).toBe('reason');
		expect(stepOf('remove')).toBe('confirm');
		expect(stepOf('blocklist_search')).toBe('confirm');
	});

	it('runs the others on the click', () => {
		for (const option of ['retry_import', 'wait', 'search', 'approve', 'scan_library'] as const) {
			expect(stepOf(option), option).toBeNull();
		}
	});
});

describe('confirmText', () => {
	it('says which download is removed, and who searches afterwards', () => {
		expect(confirmText(intervention(), 'remove')).toEqual({
			key: 'interventions.confirm.remove',
			params: { release: 'Aftersun.2022.1080p.WEB' }
		});
		expect(confirmText(intervention(), 'blocklist_search')).toEqual({
			key: 'interventions.confirm.blocklist_search',
			params: { release: 'Aftersun.2022.1080p.WEB', service: 'Radarr' }
		});
		expect(confirmText(intervention({ data: {} }), 'remove').key).toBe(
			'interventions.confirm.removeAny'
		);
		expect(confirmLabel('blocklist_search')).toBe('interventions.confirm.blocklistNow');
		expect(confirmLabel('remove')).toBe('interventions.confirm.removeNow');
	});
});

describe('data', () => {
	it('reads the release and the service, by its name', () => {
		expect(releaseOf(intervention())).toBe('Aftersun.2022.1080p.WEB');
		expect(releaseOf(intervention({ data: { release: ' ' } }))).toBeNull();
		expect(serviceOf(intervention({ data: { service: 'qbittorrent' } }))).toBe('qBittorrent');
		expect(serviceOf(intervention({ data: { service: 'other' } }))).toBe('other');
		expect(serviceOf(intervention({ data: {} }))).toBeNull();
	});

	it('names the person who decided', () => {
		expect(personOf('user:mara')).toBe('mara');
		expect(personOf('hermes')).toBe('Hermes');
		expect(personOf('system')).toBe('system');
		expect(personOf(null)).toBeNull();
	});

	it('counts open and put off ones as waiting', () => {
		expect(isActive({ state: 'open' })).toBe(true);
		expect(isActive({ state: 'snoozed' })).toBe(true);
		expect(isActive({ state: 'resolved' })).toBe(false);
		expect(isActive({ state: 'dismissed' })).toBe(false);
	});
});

describe('failureText', () => {
	const failure = (detail: unknown) => failureOf(new ApiError(409, { detail }));

	it('says first that the old download is already gone', () => {
		expect(failureText(failure({ code: 'unreachable', message: 'x', done: 'removed' }))).toEqual({
			key: 'interventions.failure.removed'
		});
		expect(failureText(failure({ code: 'refused', message: 'x', done: 'file_deleted' })).key).toBe(
			'interventions.failure.fileDeleted'
		);
	});

	it('has words for every code, and for a request decided by somebody else', () => {
		for (const code of failureCodes) {
			const { key } = failureText(failure({ code, message: 'x' }));
			expect(dictionaries.de[key], code).toBeTruthy();
			expect(dictionaries.en[key], code).toBeTruthy();
		}
		expect(failureText(failure({ code: 'expired', message: 'x' })).key).toBe(
			'interventions.failure.expired'
		);
		expect(failureText(failure({ code: 'refused', message: 'no', reason: 'wrong_state' }))).toEqual(
			{ key: 'interventions.failure.decided' }
		);
		expect(failureText(failure({ code: 'refused', message: 'no' }))).toEqual({
			key: 'interventions.failure.refused',
			params: { message: 'no' }
		});
		expect(failureText(failure({ code: 'new', message: 'x' })).key).toBe(
			'interventions.failure.other'
		);
		expect(failureText(failureOf(new ApiError(null))).key).toBe('interventions.failure.other');
	});
});

describe('the view of the page', () => {
	it('is read from the address, open by default', () => {
		expect(readShowing(new URLSearchParams('show=closed'))).toBe('closed');
		expect(readShowing(new URLSearchParams('show=nonsense'))).toBe('open');
		expect(readShowing(new URLSearchParams())).toBe('open');
		expect(statesOf('closed')).toEqual(['resolved', 'dismissed']);
		expect(statesOf('snoozed')).toEqual(['snoozed']);
	});

	it('keeps a changed intervention in its place, or drops it once it left the view', () => {
		const items = [intervention(), intervention({ id: 2 })];
		const working = intervention({ id: 2, working: true });
		expect(replaceIn(items, working, 'open').map((item) => item.working)).toEqual([false, true]);
		const snoozed = intervention({ id: 1, state: 'snoozed' });
		expect(replaceIn(items, snoozed, 'open').map((item) => item.id)).toEqual([2]);
	});
});
