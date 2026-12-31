/** What the pages say about a file and about the converting as a whole. */
import type { TranscodeItem, TranscodeState, TranscodingOverview } from '#lib/api/transcoding.ts';
import type { Tone } from '#lib/components/tone.ts';
import { hasMessage } from '#lib/i18n/index.svelte.ts';
import type { MessageKey, Text } from '#lib/i18n/translate.ts';

type Item = Pick<TranscodeItem, 'state' | 'excluded' | 'requested' | 'reason' | 'seed_until'>;

const tones: Record<TranscodeState, Tone> = {
	waiting: 'muted',
	seeding: 'muted',
	running: 'busy',
	replacing: 'busy',
	done: 'ok',
	skipped: 'muted',
	failed: 'danger'
};

/** Still to convert. */
const open: readonly TranscodeState[] = ['waiting', 'seeding'];
/** A person can ask for these to be converted now. */
const askable: readonly TranscodeState[] = ['waiting', 'seeding', 'skipped', 'failed'];

export function badge(item: Item): { label: MessageKey; tone: Tone } {
	if (item.excluded && (open.includes(item.state) || item.state === 'running')) {
		return { label: 'transcoding.item.excluded', tone: 'muted' };
	}
	if (item.requested && open.includes(item.state)) {
		return { label: 'transcoding.item.requested', tone: 'busy' };
	}
	return { label: `transcoding.item.${item.state}`, tone: tones[item.state] };
}

export function canConvert(item: Item): boolean {
	return (
		!item.excluded && askable.includes(item.state) && !(item.requested && item.state === 'waiting')
	);
}

/**
 * Why a file waits, was left or failed; `null`: nothing to add to the badge. `when` puts the end
 * of a seed time into words.
 */
export function why(item: Item, when: (iso: string) => string): Text | null {
	if (item.state === 'done' || item.reason === null) return null;
	if (item.state === 'seeding' && item.reason === 'seeding' && item.seed_until) {
		return { key: 'transcoding.item.until', params: { when: when(item.seed_until) } };
	}
	const code =
		item.state === 'failed' && item.reason === 'manager' ? 'manager_failed' : item.reason;
	const key = `transcoding.reason.${code}`;
	return hasMessage(key) ? { key } : null;
}

type Scope = Pick<TranscodingOverview, 'target_resolution' | 'large_gb_per_hour'>;

function scoped(key: 'transcoding.intro' | 'transcoding.empty.open', scope: Scope): Text {
	const params = { resolution: scope.target_resolution, limit: scope.large_gb_per_hour };
	return { key: scope.large_gb_per_hour ? `${key}Large` : key, params };
}

/** What gets converted, under the title of the page. */
export function intro(scope: Scope): Text {
	return scoped('transcoding.intro', scope);
}

/** The list is empty: there is no such file. */
export function nothingOpen(scope: Scope): Text {
	return scoped('transcoding.empty.open', scope);
}

export interface Line {
	text: MessageKey;
	/** Where to change it, if the person can. */
	link: 'connections' | 'settings' | null;
}

const links: Partial<Record<string, Line['link']>> = {
	no_tdarr: 'connections',
	unreachable: 'connections',
	credentials: 'connections',
	jellyfin: 'connections',
	no_qbittorrent: 'connections',
	manual: 'settings',
	window: 'settings'
};

/** What happens right now, in one line; `null`: nothing was checked yet. */
export function stateLine(
	overview: Pick<TranscodingOverview, 'active' | 'waiting' | 'tdarr'>
): Line | null {
	if (!overview.tdarr) return { text: 'transcoding.waiting.no_tdarr', link: 'connections' };
	if (overview.active.length > 0) {
		// A finished file waits for the playback to end.
		const held = overview.active.every((item) => item.reason === 'held');
		return {
			text: held ? 'transcoding.waiting.streaming' : 'transcoding.state.running',
			link: null
		};
	}
	const key = `transcoding.waiting.${overview.waiting}`;
	if (overview.waiting === null || !hasMessage(key)) return null;
	return { text: key, link: links[overview.waiting] ?? null };
}

/** How many files are still to convert; what runs is shown on its own. */
export function openCount(counts: TranscodingOverview['counts']): number {
	return (counts.waiting ?? 0) + (counts.seeding ?? 0);
}
