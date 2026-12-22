import type { Counts, QualityApplied, QualityPlan, ServiceCheck } from '#lib/api/quality.ts';
import { dictionaries } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import {
	changeLabel,
	moveRows,
	moveTotal,
	movedParts,
	profilesSentence,
	reasonLabel,
	serviceLabel,
	serviceState,
	serviceTone,
	stateLabel,
	stateTone
} from './words.ts';

function counts(to_move: number, total: number): Counts {
	return { on_profile: total - to_move, total, to_move, by_profile: {} };
}

describe('profilesSentence', () => {
	it('names the profiles with the most titles first, and a title without one as "none"', () => {
		expect(profilesSentence({ Any: 2, '': 1, 'HD-1080p': 3 }, 'no profile')).toBe(
			'HD-1080p: 3, Any: 2, no profile: 1'
		);
	});

	it('sorts profiles with as many titles by name and leaves out empty ones', () => {
		expect(profilesSentence({ B: 1, A: 1, C: 0 }, 'x')).toBe('A: 1, B: 1');
		expect(profilesSentence({}, 'x')).toBe('');
	});
});

describe('serviceState', () => {
	const base: ServiceCheck = {
		service: 'radarr',
		connected: true,
		profile_id: 3,
		counts: null,
		error: null
	};

	it('tells a missing connection, a service that cannot be asked, a profile and no profile', () => {
		expect(serviceState({ ...base, connected: false, profile_id: null })).toBe('not_connected');
		expect(serviceState({ ...base, profile_id: null, error: 'Radarr: not reachable' })).toBe(
			'error'
		);
		expect(serviceState(base)).toBe('ready');
		expect(serviceState({ ...base, profile_id: null })).toBe('no_profile');
	});

	it('gives a state that waits on a person the warning colour', () => {
		expect(serviceTone.no_profile).toBe('warn');
		expect(serviceTone.error).toBe('danger');
		expect(serviceTone.ready).toBe('ok');
	});
});

describe('moving titles', () => {
	const plan: QualityPlan = {
		services: { bazarr: counts(5, 8), radarr: counts(3, 40), sonarr: counts(0, 12) }
	};

	it('lists the services that have titles to move, in the order of the page', () => {
		expect(moveRows(plan)).toEqual([
			{ service: 'radarr', count: 3, total: 40 },
			{ service: 'bazarr', count: 5, total: 8 }
		]);
		expect(moveTotal(plan)).toBe(8);
	});

	it('has nothing to move for a service that is not connected, or none at all', () => {
		expect(moveRows({ services: {} })).toEqual([]);
		expect(moveTotal({ services: { radarr: counts(0, 3) } })).toBe(0);
	});

	it('names what was moved, not the services that moved nothing', () => {
		const applied: QualityApplied = {
			report: { at: '2026-12-11T10:00:00Z', actor: 'user:alex', outcomes: [] },
			moved: { radarr: 3, sonarr: 0, bazarr: 5 },
			failed: {}
		};

		expect(movedParts(applied)).toEqual([
			{ service: 'radarr', count: 3 },
			{ service: 'bazarr', count: 5 }
		]);
	});
});

describe('the words', () => {
	it('knows the reasons a service is left out, and no others', () => {
		expect(reasonLabel('no_connection')).toBe('quality.reason.no_connection');
		expect(reasonLabel('no_languages')).toBe('quality.reason.no_languages');
		expect(reasonLabel('something_new')).toBeNull();
		expect(reasonLabel(null)).toBeNull();
	});

	it('exist in German and English for every state, change, reason and service state', () => {
		const keys = [
			...(['done', 'unchanged', 'skipped', 'failed'] as const).map(stateLabel),
			...(['formats', 'profile', 'removed', 'languages', 'default'] as const).map(changeLabel),
			...(['no_connection', 'no_languages'] as const).map((reason) => reasonLabel(reason)!),
			...(['not_connected', 'error', 'ready', 'no_profile'] as const).map(serviceLabel)
		];

		for (const key of keys) {
			expect(dictionaries.de[key], key).toBeTruthy();
			expect(dictionaries.en[key], key).toBeTruthy();
		}
		expect(stateTone.failed).toBe('danger');
	});
});
