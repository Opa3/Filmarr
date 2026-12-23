import type { BlockedRelease } from '#lib/api/blocklist.ts';
import { dictionaries } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import { findBlocked, rowKey, whyBlocked } from './blocklist.ts';

function blocked(overrides: Partial<BlockedRelease> = {}): BlockedRelease {
	return {
		service: 'radarr',
		id: 1,
		release: 'Arrival.2016.German.DL.1080p-BAD',
		title: { id: 4, kind: 'movie', name: 'Arrival', year: 2016 },
		blocked_at: '2026-12-10T10:00:00Z',
		message: null,
		indexer: 'DemoIndexer',
		protocol: 'usenet',
		quality: 'Bluray-1080p',
		...overrides
	};
}

describe('whyBlocked', () => {
	it('has words of its own for what was blocked by hand', () => {
		const why = whyBlocked(blocked({ service: 'sonarr', message: 'Manually marked as failed' }));
		expect(why).toEqual({ key: 'activity.blocklist.byHand', params: { service: 'Sonarr' } });
		expect(dictionaries.en['activity.blocklist.byHand']).toBeTruthy();
	});

	it('leaves the words of the download client alone, and says nothing without any', () => {
		const message = 'Unpacking failed, write error or disk is full?';
		expect(whyBlocked(blocked({ message }))).toEqual({ text: message });
		expect(whyBlocked(blocked({ message: ' ' }))).toBeNull();
		expect(whyBlocked(blocked())).toBeNull();
	});
});

describe('findBlocked', () => {
	const items = [
		blocked(),
		blocked({ id: 2, release: 'Dark.S01E02-BAD', title: null, indexer: 'Other' }),
		blocked({ id: 3, release: null, title: null, indexer: null })
	];

	it('finds words of the release, the title and the indexer', () => {
		const ids = (query: string) => findBlocked(items, query).map((item) => item.id);
		expect(ids('')).toEqual([1, 2, 3]);
		expect(ids('arrival 2016')).toEqual([1]);
		expect(ids('dark.s01e02')).toEqual([2]);
		expect(ids('BAD other')).toEqual([2]);
		expect(ids('nothing')).toEqual([]);
	});
});

describe('rowKey', () => {
	it('keeps the same number of two services apart', () => {
		expect(rowKey(blocked())).not.toBe(rowKey(blocked({ service: 'sonarr' })));
	});
});
