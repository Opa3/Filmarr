/** How a playback is put in words: what was watched, how it ended, how long it took. */
import type { Playback } from '#lib/api/playback.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import { episodeCode } from '#lib/titles/status.ts';

/** `S01E02` or `S01E02–E03` for an episode, empty for a film. */
export function episodeOf(
	playback: Pick<Playback, 'item_kind' | 'season_number' | 'episode_number' | 'episode_number_end'>
): string {
	if (
		playback.item_kind !== 'episode' ||
		playback.season_number === null ||
		playback.episode_number === null
	) {
		return '';
	}
	const code = episodeCode(playback.season_number, playback.episode_number);
	const end = playback.episode_number_end;
	return end !== null && end > playback.episode_number
		? `${code}–E${String(end).padStart(2, '0')}`
		: code;
}

/** The name a list shows first: the series of an episode, else the film. */
export function headline(playback: Pick<Playback, 'title' | 'series_name' | 'name'>): string {
	return playback.title?.name ?? playback.series_name ?? playback.name;
}

export interface PlaybackWord {
	label: MessageKey;
	tone: Tone;
}

/**
 * How it stands: running or paused, watched to the end, stopped part way, or only known from
 * what Jellyfin keeps.
 */
export function playbackWord(
	playback: Pick<Playback, 'ended_at' | 'paused' | 'completed' | 'end' | 'progress'>
): PlaybackWord {
	if (playback.ended_at === null) {
		return playback.paused
			? { label: 'playback.state.paused', tone: 'warn' }
			: { label: 'playback.state.running', tone: 'busy' };
	}
	if (playback.completed) return { label: 'playback.state.completed', tone: 'ok' };
	if (playback.end === 'unknown' && playback.progress === null) {
		return { label: 'playback.state.started', tone: 'muted' };
	}
	if (playback.completed === false || playback.progress !== null) {
		return { label: 'playback.state.stopped', tone: 'muted' };
	}
	return { label: 'playback.state.ended', tone: 'muted' };
}

/**
 * How long it ran, in seconds: from start to end, or to the last look while it runs. `null` when
 * the start is not known.
 */
export function watchedSeconds(
	playback: Pick<Playback, 'start_known' | 'started_at' | 'ended_at' | 'last_seen_at'>,
	now: Date = new Date()
): number | null {
	if (!playback.start_known) return null;
	const end = playback.ended_at ? new Date(playback.ended_at) : now;
	const seconds = (end.getTime() - new Date(playback.started_at).getTime()) / 1000;
	return seconds > 0 ? seconds : null;
}

/** Device and app in one, without saying the same twice. */
export function deviceOf(playback: Pick<Playback, 'device' | 'client'>): string {
	const parts = [playback.device, playback.client].filter((part): part is string => !!part);
	return [...new Set(parts)].join(' · ');
}
