import type { TranscodeItem } from '#lib/api/transcoding.ts';
import { hasMessage, t } from '#lib/i18n/index.svelte.ts';
import { describe, expect, it } from 'vitest';
import { badge, canConvert, intro, nothingOpen, openCount, stateLine, why } from './words.ts';

function item(values: Partial<TranscodeItem> = {}): TranscodeItem {
	return {
		id: 1,
		title_id: 7,
		kind: 'movie',
		name: 'Sample Film',
		label: '',
		state: 'waiting',
		reason: null,
		detail: null,
		size_bytes: 1000,
		size_after: null,
		width: 3840,
		height: 2160,
		progress: null,
		eta: null,
		encoder: null,
		seed_until: null,
		requested: false,
		finished_at: null,
		excluded: false,
		...values
	};
}

const when = (iso: string) => `<${iso}>`;

/** Every code the backend can give an item (controller, plugin, result check). */
const reasons = [
	'streaming',
	'connection_off',
	'excluded',
	'switched_off',
	'queued',
	'held',
	'manager',
	'seeding',
	'no_qbittorrent',
	'small_enough',
	'dolby_vision',
	'no_video',
	'bigger',
	'not_found',
	'outside_root',
	'tdarr_error',
	'cancelled',
	'no_encoder',
	'no_result',
	'duration',
	'too_large',
	'too_small',
	'codec',
	'audio_lost',
	'hdr',
	'replace'
];

const waiting = [
	'no_tdarr',
	'unreachable',
	'credentials',
	'streaming',
	'jellyfin',
	'window',
	'seeding',
	'no_qbittorrent',
	'auto_accept',
	'tdarr_paused',
	'manual',
	'nothing'
];

describe('why', () => {
	it('has words for every reason of the backend', () => {
		for (const reason of reasons) {
			const text = why(item({ state: 'skipped', reason }), when);
			expect(text && hasMessage(text.key), reason).toBe(true);
		}
	});

	it('names the end of the seed time', () => {
		const seeding = item({ state: 'seeding', reason: 'seeding', seed_until: '2026-12-30T10:00Z' });

		expect(why(seeding, when)).toEqual({
			key: 'transcoding.item.until',
			params: { when: '<2026-12-30T10:00Z>' }
		});
	});

	it('says that the service did not answer where waiting for it ended in a failure', () => {
		expect(why(item({ state: 'failed', reason: 'manager' }), when)).toEqual({
			key: 'transcoding.reason.manager_failed'
		});
		expect(why(item({ state: 'replacing', reason: 'manager' }), when)).toEqual({
			key: 'transcoding.reason.manager'
		});
	});

	it('says nothing for a finished file and for a code it does not know', () => {
		expect(why(item({ state: 'done', reason: 'queued' }), when)).toBeNull();
		expect(why(item({ state: 'failed', reason: 'something_new' }), when)).toBeNull();
		expect(why(item(), when)).toBeNull();
	});
});

describe('badge', () => {
	it('shows the state', () => {
		expect(badge(item({ state: 'running' }))).toEqual({
			label: 'transcoding.item.running',
			tone: 'busy'
		});
		expect(badge(item({ state: 'failed' })).tone).toBe('danger');
	});

	it('shows an excluded file and one a person asked for', () => {
		expect(badge(item({ excluded: true })).label).toBe('transcoding.item.excluded');
		expect(badge(item({ excluded: true, state: 'done' })).label).toBe('transcoding.item.done');
		expect(badge(item({ requested: true })).label).toBe('transcoding.item.requested');
		expect(badge(item({ requested: true, state: 'running' })).label).toBe(
			'transcoding.item.running'
		);
	});
});

describe('canConvert', () => {
	it('offers it for files that wait, were left or failed', () => {
		for (const state of ['waiting', 'seeding', 'skipped', 'failed'] as const) {
			expect(canConvert(item({ state })), state).toBe(true);
		}
		for (const state of ['running', 'replacing', 'done'] as const) {
			expect(canConvert(item({ state })), state).toBe(false);
		}
	});

	it('does not offer it again, nor for an excluded title', () => {
		expect(canConvert(item({ requested: true }))).toBe(false);
		expect(canConvert(item({ excluded: true }))).toBe(false);
	});
});

describe('stateLine', () => {
	const idle = { active: [], waiting: null, tdarr: true };

	it('has words for every code of the backend', () => {
		for (const code of waiting) {
			const line = stateLine({ ...idle, waiting: code });
			expect(line && hasMessage(line.text), code).toBe(true);
		}
	});

	it('leads to where it can be changed', () => {
		expect(stateLine({ ...idle, waiting: 'jellyfin' })?.link).toBe('connections');
		expect(stateLine({ ...idle, waiting: 'manual' })?.link).toBe('settings');
		expect(stateLine({ ...idle, waiting: 'auto_accept' })?.link).toBeNull();
		expect(stateLine({ ...idle, tdarr: false })).toEqual({
			text: 'transcoding.waiting.no_tdarr',
			link: 'connections'
		});
	});

	it('says that something runs, and nothing before the first look', () => {
		expect(stateLine({ ...idle, active: [item({ state: 'running' })] })?.text).toBe(
			'transcoding.state.running'
		);
		expect(stateLine(idle)).toBeNull();
	});
});

describe('openCount', () => {
	it('counts what still waits, not what runs', () => {
		expect(openCount({ waiting: 2, seeding: 1, running: 1, replacing: 1, done: 9 })).toBe(3);
		expect(openCount({})).toBe(0);
	});
});

describe('what gets converted', () => {
	const said = (text: ReturnType<typeof intro>) => t(text.key, text.params);

	it('names the limit for large files only when it is on', () => {
		const off = { target_resolution: 1080, large_gb_per_hour: 0 };
		const on = { target_resolution: 1080, large_gb_per_hour: 6 };

		for (const sentence of [intro, nothingOpen]) {
			expect(said(sentence(off))).toContain('1080p');
			expect(said(sentence(off))).not.toContain('GB');
			expect(said(sentence(on))).toContain('1080p');
			expect(said(sentence(on))).toContain('6 GB');
		}
	});
});
