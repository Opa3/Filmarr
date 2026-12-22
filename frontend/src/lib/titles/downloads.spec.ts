import type { ClientDownload, QueueDownload } from '#lib/api/titles.ts';
import { describe, expect, it } from 'vitest';
import { downloadWord } from './downloads.ts';
import { episodeWord } from './episodes.ts';

const item = (
	changes: Partial<QueueDownload> = {},
	client: Partial<ClientDownload> | null = null
) =>
	({
		download_id: 'abc',
		status: 'downloading',
		tracked_state: 'downloading',
		tracked_status: 'ok',
		client: client as ClientDownload | null,
		...changes
	}) as QueueDownload;

describe('downloadWord', () => {
	it('puts what Radarr and Sonarr say about the import first', () => {
		expect(downloadWord(item({ tracked_state: 'importBlocked' }, { state: 'completed' }))).toBe(
			'importBlocked'
		);
		expect(downloadWord(item({ tracked_state: 'importPending' }))).toBe('importing');
		expect(downloadWord(item({ tracked_state: 'failedPending' }))).toBe('failed');
	});

	it('then what the client does', () => {
		expect(downloadWord(item({}, { state: 'stalled' }))).toBe('stalled');
		expect(downloadWord(item({}, { state: 'paused' }))).toBe('paused');
		expect(downloadWord(item({}, { state: 'seeding' }))).toBe('loaded');
		expect(downloadWord(item({ status: 'queued' }))).toBe('queued');
		expect(downloadWord(item())).toBe('downloading');
	});

	it('knows a release held back by a delay profile', () => {
		expect(downloadWord(item({ download_id: null, status: 'delay' }))).toBe('held');
	});
});

describe('episodeWord', () => {
	const now = new Date('2026-12-10T12:00:00Z');
	const episode = {
		season_number: 1,
		episode_number: 1,
		name: null,
		air_date: '2026-01-01',
		aired_at: '2026-01-01T02:00:00Z',
		monitored: true,
		has_file: false,
		downloading: false
	};

	it('says whether an episode is there, loads, is missing or still to come', () => {
		expect(episodeWord({ ...episode, has_file: true }, now)).toBe('there');
		expect(episodeWord({ ...episode, downloading: true }, now)).toBe('downloading');
		expect(episodeWord(episode, now)).toBe('missing');
		expect(episodeWord({ ...episode, monitored: false }, now)).toBe('unmonitored');
		expect(episodeWord({ ...episode, aired_at: '2027-01-01T02:00:00Z' }, now)).toBe('upcoming');
		expect(episodeWord({ ...episode, air_date: null, aired_at: null }, now)).toBe('upcoming');
	});
});
