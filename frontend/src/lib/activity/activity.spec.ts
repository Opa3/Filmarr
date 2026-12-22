import type { QueueDownload } from '#lib/api/titles.ts';
import { describe, expect, it } from 'vitest';
import { historyShowSearch, historyShowTypes, readHistoryShow } from './history.ts';
import { totalSpeed } from './speed.ts';

describe('the filter of the history', () => {
	it('goes into the address and comes back from it', () => {
		expect(historyShowSearch('downloads')).toBe('?show=downloads');
		expect(historyShowSearch('all')).toBe('');
		expect(readHistoryShow(new URLSearchParams('?show=arrivals'))).toBe('arrivals');
		expect(readHistoryShow(new URLSearchParams('?show=toString'))).toBe('all');
	});

	it('asks for the events of its group', () => {
		expect(historyShowTypes('all')).toEqual([]);
		expect(historyShowTypes('arrivals')).toEqual(['title.available', 'subtitles.complete']);
	});
});

describe('totalSpeed', () => {
	const download = (state: string, speed: number | null): QueueDownload =>
		({
			download_id: 'x',
			status: 'downloading',
			tracked_state: 'downloading',
			tracked_status: 'ok',
			client: { state, speed }
		}) as unknown as QueueDownload;

	it('adds up what loads', () => {
		expect(totalSpeed([download('downloading', 1000), download('downloading', 500)])).toBe(1500);
		expect(totalSpeed([download('paused', 1000)])).toBeNull();
		expect(totalSpeed([])).toBeNull();
	});
});
