/**
 * What happened to a title, in the language of the page. The backend writes the German
 * sentence into `message`; the pages build their own from `event_type` and `data`
 * (docs/datenmodell.md, "Ereignisse"), so English reads as English.
 */
import type { EpisodeRef, HistoryEntry } from '#lib/api/titles.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey, Text } from '#lib/i18n/translate.ts';
import { describeIntervention } from '#lib/interventions/history.ts';
import { episodeRange } from './status.ts';

/** The events of titles, in the order a title goes through them. */
export const historyTypes = [
	'request.created',
	'request.approved',
	'request.declined',
	'request.failed',
	'title.added',
	'release.grabbed',
	'download.failed',
	'title.imported',
	'title.available',
	'subtitles.complete',
	'title.removed'
] as const;
export type HistoryType = (typeof historyTypes)[number];

const labels: Record<HistoryType, MessageKey> = {
	'request.created': 'titles.event.request.created',
	'request.approved': 'titles.event.request.approved',
	'request.declined': 'titles.event.request.declined',
	'request.failed': 'titles.event.request.failed',
	'title.added': 'titles.event.title.added',
	'release.grabbed': 'titles.event.release.grabbed',
	'download.failed': 'titles.event.download.failed',
	'title.imported': 'titles.event.title.imported',
	'title.available': 'titles.event.title.available',
	'subtitles.complete': 'titles.event.subtitles.complete',
	'title.removed': 'titles.event.title.removed'
};

const tones: Record<HistoryType, Tone> = {
	'request.created': 'warn',
	'request.approved': 'busy',
	'request.declined': 'muted',
	'request.failed': 'danger',
	'title.added': 'muted',
	'release.grabbed': 'busy',
	'download.failed': 'danger',
	'title.imported': 'busy',
	'title.available': 'ok',
	'subtitles.complete': 'ok',
	'title.removed': 'muted'
};

/** Filters of the history, each a few event types. */
export const historyGroups = {
	requests: ['request.created', 'request.approved', 'request.declined', 'request.failed'],
	downloads: ['release.grabbed', 'download.failed', 'title.imported'],
	arrivals: ['title.available', 'subtitles.complete'],
	library: ['title.added', 'title.removed']
} as const satisfies Record<string, readonly HistoryType[]>;
export type HistoryGroup = keyof typeof historyGroups;

export function isHistoryType(value: string): value is HistoryType {
	return (historyTypes as readonly string[]).includes(value);
}

export interface Described {
	/** What happened, one short sentence. */
	text: Text;
	tone: Tone;
	/** Details in the words of the services (release, quality, reason), not translated. */
	detail: string[];
}

function str(value: unknown): string | null {
	return typeof value === 'string' && value.trim() ? value : null;
}

function numbers(value: unknown): number[] {
	return Array.isArray(value) ? value.filter((item): item is number => Number.isInteger(item)) : [];
}

function episodes(value: unknown): EpisodeRef[] {
	if (!Array.isArray(value)) return [];
	const found: EpisodeRef[] = [];
	for (const item of value) {
		if (!item || typeof item !== 'object') continue;
		const { season, episode } = item as { season?: unknown; episode?: unknown };
		if (Number.isInteger(season) && Number.isInteger(episode)) {
			found.push({ season_number: season as number, episode_number: episode as number });
		}
	}
	return found;
}

/** `radarr` → `Radarr`. */
function serviceName(value: unknown): string {
	const name = str(value) ?? '';
	return name.charAt(0).toUpperCase() + name.slice(1);
}

export function describeHistory(entry: Pick<HistoryEntry, 'event_type' | 'data'>): Described {
	const data = entry.data;
	if (!isHistoryType(entry.event_type)) {
		const intervention = describeIntervention(entry);
		if (intervention) return intervention;
		return {
			text: { key: 'titles.event.other', params: { type: entry.event_type } },
			tone: 'muted',
			detail: []
		};
	}
	const type = entry.event_type;
	const detail: string[] = [];
	const params: Record<string, string> = {};
	let key = labels[type];

	switch (type) {
		case 'request.created':
		case 'request.approved':
		case 'request.declined':
		case 'request.failed': {
			const person = str(type === 'request.created' ? data.requested_by : data.decided_by);
			if (person && type !== 'request.failed') {
				key = `${labels[type]}By` as MessageKey;
				params.person = person;
			}
			const seasons = numbers(data.seasons);
			if (seasons.length)
				detail.push(seasons.map((season) => `S${String(season).padStart(2, '0')}`).join(', '));
			if (data.is_4k === true) detail.push('4K');
			const reason = str(data.reason);
			if (reason) detail.push(reason);
			break;
		}
		case 'title.added':
		case 'title.removed':
			params.service = serviceName(data.service);
			break;
		case 'release.grabbed':
		case 'download.failed':
		case 'title.imported': {
			const range = episodeRange(episodes(data.episodes));
			if (range) detail.push(range);
			for (const field of [data.release, data.quality, data.indexer]) {
				const value = str(field);
				if (value && !detail.includes(value)) detail.push(value);
			}
			const reason = type === 'download.failed' ? str(data.reason) : null;
			if (reason) detail.push(reason);
			break;
		}
		case 'title.available': {
			// A series: how many episodes arrived with this step; a film or the first arrival
			// of a series reads the same as before.
			const added = data.new_episodes;
			if (typeof added === 'number' && added > 0 && data.episodes !== added) {
				key = 'titles.event.title.availableEpisodes';
				params.count = String(added);
			}
			break;
		}
		case 'subtitles.complete': {
			const languages = Array.isArray(data.languages)
				? data.languages.filter((item): item is string => typeof item === 'string')
				: [];
			if (languages.length) detail.push(languages.join(', '));
			break;
		}
	}
	return { text: { key, params }, tone: tones[type], detail };
}
