import type { Suggestion } from '#lib/api/cleanup.ts';
import type { Title } from '#lib/api/titles.ts';
import { formatBytes, formatRelative } from '#lib/format.ts';
import { describe, expect, it } from 'vitest';
import { nothing, reason, rulesSentence } from './words.ts';

const NOW = new Date('2026-12-10T12:00:00Z');
const GB = 1024 ** 3;

function suggestion(over: Partial<Suggestion>): Suggestion {
	return {
		title: { id: 1, kind: 'movie', name: 'Arrival' } as Title,
		season_number: null,
		rule: 'long_ago',
		size_bytes: 9 * GB,
		episodes: null,
		added_at: '2025-06-01T12:00:00Z',
		watched: true,
		last_watched_at: '2025-09-10T20:30:00Z',
		last_watched_by: 'Alex',
		requested_by: [],
		only_in_jellyfin: false,
		dismissed_at: null,
		...over
	};
}

describe('reason', () => {
	it('says when and by whom it was watched last', () => {
		expect(reason(suggestion({}), 'de', NOW)).toEqual({
			key: 'cleanup.reason.longAgoBy',
			params: { when: 'letztes Jahr', name: 'Alex' }
		});
		expect(reason(suggestion({ last_watched_by: null }), 'en', NOW).key).toBe(
			'cleanup.reason.longAgo'
		);
	});

	it('says when it came, for what nobody watched', () => {
		expect(
			reason(suggestion({ rule: 'never', watched: false, last_watched_at: null }), 'de', NOW)
		).toEqual({
			key: 'cleanup.reason.never',
			params: { added: formatRelative('2025-06-01T12:00:00Z', 'de', NOW) }
		});
	});

	it('puts the size first for big titles', () => {
		const big = suggestion({ rule: 'large', size_bytes: 52 * GB });

		expect(reason(big, 'de', NOW)).toEqual({
			key: 'cleanup.reason.largeBy',
			params: { size: formatBytes(52 * GB, 'de'), when: 'letztes Jahr', name: 'Alex' }
		});
		expect(reason({ ...big, watched: false, last_watched_at: null }, 'de', NOW).key).toBe(
			'cleanup.reason.largeNever'
		);
		expect(reason({ ...big, last_watched_at: null }, 'de', NOW).key).toBe(
			'cleanup.reason.largeUnknown'
		);
	});

	it('says so when Jellyfin did not tell the time', () => {
		expect(reason(suggestion({ last_watched_at: null }), 'de', NOW).key).toBe(
			'cleanup.reason.longAgoUnknown'
		);
	});
});

describe('rulesSentence', () => {
	it('names the thresholds and whether seasons count on their own', () => {
		const rules = {
			watched_months: 12,
			never_months: 6,
			large_bytes: 50 * GB,
			large_months: 4,
			seasons: true
		};

		expect(rulesSentence(rules, 'de')).toEqual({
			key: 'cleanup.rules',
			params: { watched: 12, never: 6, size: formatBytes(50 * GB, 'de'), large: 4 }
		});
		expect(rulesSentence({ ...rules, seasons: false }, 'de').key).toBe('cleanup.rules.noSeasons');
	});
});

describe('nothing', () => {
	const rules = {
		watched_months: 12,
		never_months: 6,
		large_bytes: 50 * GB,
		large_months: 4,
		seasons: true
	};

	it('says what was checked and why it stays', () => {
		const found = nothing(
			{ titles: 35, watched_lately: 5, too_new: 30, unknown: 0 },
			rules,
			'movie'
		);

		expect(found.title).toBe('cleanup.empty.movie');
		expect(found.sentences.map((sentence) => sentence.key)).toEqual([
			'cleanup.empty.checked',
			'cleanup.empty.hint'
		]);
		expect(found.sentences[0].params).toEqual({
			titles: 35,
			watched: 12,
			lately: 5,
			never: 6,
			fresh: 30
		});
	});

	it('says when there is nothing to check yet', () => {
		const found = nothing({ titles: 0, watched_lately: 0, too_new: 0, unknown: 0 }, rules, 'all');

		expect(found.title).toBe('cleanup.empty.title');
		expect(found.sentences.map((sentence) => sentence.key)).toEqual(['cleanup.empty.noFiles']);
	});
});
