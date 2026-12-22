import type { Playback } from '#lib/api/playback.ts';
import { describe, expect, it } from 'vitest';
import { deviceOf, episodeOf, headline, playbackWord, watchedSeconds } from './words.ts';

const base: Playback = {
	id: 1,
	user_id: 'u1',
	user_name: 'Anna',
	item_kind: 'episode',
	name: 'Half Loop',
	year: null,
	series_name: 'Severance',
	season_number: 1,
	episode_number: 2,
	episode_number_end: null,
	device: 'iPad',
	client: 'Jellyfin iOS',
	method: 'DirectPlay',
	started_at: '2026-12-09T20:00:00Z',
	start_known: true,
	ended_at: '2026-12-09T20:50:00Z',
	end: 'stopped',
	last_seen_at: '2026-12-09T20:50:00Z',
	paused: false,
	position_seconds: 3000,
	runtime_seconds: 3000,
	progress: 1,
	completed: true,
	sources: ['sessions'],
	title: null
};

describe('a playback in words', () => {
	it('names the episode, also a double one', () => {
		expect(episodeOf(base)).toBe('S01E02');
		expect(episodeOf({ ...base, episode_number_end: 3 })).toBe('S01E02–E03');
		expect(episodeOf({ ...base, item_kind: 'movie' })).toBe('');
	});

	it('leads with the series, else the film', () => {
		expect(headline(base)).toBe('Severance');
		expect(headline({ ...base, series_name: null, name: 'Dune' })).toBe('Dune');
	});

	it('says how it stands', () => {
		expect(playbackWord({ ...base, ended_at: null }).label).toBe('playback.state.running');
		expect(playbackWord({ ...base, ended_at: null, paused: true }).label).toBe(
			'playback.state.paused'
		);
		expect(playbackWord(base)).toEqual({ label: 'playback.state.completed', tone: 'ok' });
		expect(playbackWord({ ...base, completed: false, progress: 0.3 }).label).toBe(
			'playback.state.stopped'
		);
		expect(playbackWord({ ...base, completed: null, progress: null, end: 'unknown' }).label).toBe(
			'playback.state.started'
		);
		expect(playbackWord({ ...base, completed: null, progress: null }).label).toBe(
			'playback.state.ended'
		);
	});

	it('knows how long it ran only with a known start', () => {
		expect(watchedSeconds(base)).toBe(3000);
		expect(watchedSeconds({ ...base, start_known: false })).toBeNull();
		expect(watchedSeconds({ ...base, ended_at: null }, new Date('2026-12-09T20:10:00Z'))).toBe(600);
	});

	it('says device and app once each', () => {
		expect(deviceOf(base)).toBe('iPad · Jellyfin iOS');
		expect(deviceOf({ ...base, client: 'iPad' })).toBe('iPad');
		expect(deviceOf({ ...base, device: null, client: null })).toBe('');
	});
});
