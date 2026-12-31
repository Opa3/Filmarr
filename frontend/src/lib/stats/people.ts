// Helpers for the tabs "Personen" and "Technik" of the statistics page.

import type { Methods } from '#lib/api/stats.ts';
import { durationParts, type DurationPart } from '#lib/format.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

const HOUR = 3600;

/**
 * Watched time the way people say it: whole hours from ten hours on ("42 Std"), not days,
 * below that hours and minutes, below one hour minutes.
 */
export function watchParts(seconds: number): DurationPart[] {
	if (seconds >= 10 * HOUR) {
		return [{ key: 'duration.hours', count: Math.round(seconds / HOUR) }];
	}
	if (seconds < 60) return [{ key: 'duration.minutes', count: 0 }];
	return durationParts(seconds - (seconds % 60));
}

/** What someone watched more of, and its part of the time; `null`: no time counted. */
export function mostly(
	movieSeconds: number,
	episodeSeconds: number
): { kind: 'movies' | 'series'; share: number } | null {
	const total = movieSeconds + episodeSeconds;
	if (total <= 0) return null;
	const kind = episodeSeconds > movieSeconds ? 'series' : 'movies';
	return { kind, share: Math.max(movieSeconds, episodeSeconds) / total };
}

/** The part of the watched time Jellyfin converted something for; `null`: no time known. */
export function convertedShare(methods: Methods): number | null {
	const total = methods.direct + methods.audio + methods.video;
	return total > 0 ? (methods.audio + methods.video) / total : null;
}

const reasonKinds: [MessageKey, RegExp][] = [
	['stats.reason.hdr', /^VideoRangeType/],
	['stats.reason.resolution', /^VideoResolution/],
	['stats.reason.bitrate', /Bitrate/],
	['stats.reason.subtitles', /^Subtitle/],
	['stats.reason.audio', /Audio/],
	['stats.reason.video', /Video|RefFrames/],
	['stats.reason.container', /^Container/]
];

/** Jellyfin's reason for converting, in words: many of its values mean the same to people. */
export function reasonKey(reason: string): MessageKey {
	return reasonKinds.find(([, pattern]) => pattern.test(reason))?.[0] ?? 'stats.reason.other';
}

/** Uploaded per loaded; `null` without anything loaded. */
export function ratio(uploaded: number, downloaded: number): number | null {
	return downloaded > 0 ? uploaded / downloaded : null;
}
