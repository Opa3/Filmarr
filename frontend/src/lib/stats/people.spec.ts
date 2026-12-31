import { describe, expect, it } from 'vitest';
import { convertedShare, mostly, ratio, reasonKey, watchParts } from './people.ts';
import { readTab, statsSearch } from './tabs.ts';

describe('watchParts', () => {
	it('counts whole hours from ten hours on, never days', () => {
		expect(watchParts(42 * 3600 + 1700)).toEqual([{ key: 'duration.hours', count: 42 }]);
		expect(watchParts(100 * 3600)).toEqual([{ key: 'duration.hours', count: 100 }]);
	});

	it('says hours and minutes below ten hours, without seconds', () => {
		expect(watchParts(3 * 3600 + 20 * 60 + 5)).toEqual([
			{ key: 'duration.hours', count: 3 },
			{ key: 'duration.minutes', count: 20 }
		]);
		expect(watchParts(125)).toEqual([{ key: 'duration.minutes', count: 2 }]);
		expect(watchParts(30)).toEqual([{ key: 'duration.minutes', count: 0 }]);
	});
});

describe('mostly', () => {
	it('names what takes the larger part of the time', () => {
		expect(mostly(100, 300)).toEqual({ kind: 'series', share: 0.75 });
		expect(mostly(300, 100)).toEqual({ kind: 'movies', share: 0.75 });
		expect(mostly(0, 0)).toBeNull();
	});
});

describe('convertedShare', () => {
	it('counts sound and picture, and nothing without a known method', () => {
		expect(convertedShare({ direct: 68, audio: 12, video: 20 })).toBeCloseTo(0.32);
		expect(convertedShare({ direct: 0, audio: 0, video: 0 })).toBeNull();
	});
});

describe('reasonKey', () => {
	it('groups the reasons of Jellyfin', () => {
		expect(reasonKey('VideoCodecNotSupported')).toBe('stats.reason.video');
		expect(reasonKey('VideoRangeTypeNotSupported')).toBe('stats.reason.hdr');
		expect(reasonKey('VideoResolutionNotSupported')).toBe('stats.reason.resolution');
		expect(reasonKey('VideoBitDepthNotSupported')).toBe('stats.reason.video');
		expect(reasonKey('RefFramesNotSupported')).toBe('stats.reason.video');
		expect(reasonKey('AudioBitrateNotSupported')).toBe('stats.reason.bitrate');
		expect(reasonKey('ContainerBitrateExceedsLimit')).toBe('stats.reason.bitrate');
		expect(reasonKey('ContainerNotSupported')).toBe('stats.reason.container');
		expect(reasonKey('AudioCodecNotSupported')).toBe('stats.reason.audio');
		expect(reasonKey('SecondaryAudioNotSupported')).toBe('stats.reason.audio');
		expect(reasonKey('SubtitleCodecNotSupported')).toBe('stats.reason.subtitles');
		expect(reasonKey('DirectPlayError')).toBe('stats.reason.other');
	});
});

describe('ratio', () => {
	it('is uploaded per loaded, unknown with nothing loaded', () => {
		expect(ratio(1600, 1000)).toBe(1.6);
		expect(ratio(100, 0)).toBeNull();
	});
});

describe('readTab and statsSearch', () => {
	it('read the tab, the overview without one or with an unknown one', () => {
		expect(readTab(new URLSearchParams('tab=people'))).toBe('people');
		expect(readTab(new URLSearchParams('tab=tech&period=days'))).toBe('tech');
		expect(readTab(new URLSearchParams('tab=other'))).toBe('overview');
		expect(readTab(new URLSearchParams())).toBe('overview');
	});

	it('leave the defaults out of the address', () => {
		expect(statsSearch('overview', 'weeks')).toBe('');
		expect(statsSearch('overview', 'days')).toBe('?period=days');
		expect(statsSearch('tech', 'weeks')).toBe('?tab=tech');
		expect(statsSearch('people', 'months')).toBe('?tab=people&period=months');
	});
});
