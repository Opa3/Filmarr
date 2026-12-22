/**
 * How the pages name the state of a title: the word for each status, problem and step of the
 * track, and the colour of its dot (docs/datenmodell.md).
 */
import type {
	EpisodeRef,
	Problem,
	StepState,
	Title,
	TitleKind,
	TitleStatus,
	TrackStage
} from '#lib/api/titles.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

export const statusLabel: Record<TitleStatus, MessageKey> = {
	requested: 'titles.status.requested',
	declined: 'titles.status.declined',
	approved: 'titles.status.approved',
	wanted: 'titles.status.wanted',
	unmonitored: 'titles.status.unmonitored',
	upcoming: 'titles.status.upcoming',
	downloading: 'titles.status.downloading',
	importing: 'titles.status.importing',
	imported: 'titles.status.imported',
	partial: 'titles.status.partial',
	available: 'titles.status.available',
	complete: 'titles.status.complete',
	removed: 'titles.status.removed'
};

/** `warn`: waits on a person; `busy`: a service works on it; `ok`: there. */
export const statusTone: Record<TitleStatus, Tone> = {
	requested: 'warn',
	declined: 'muted',
	approved: 'busy',
	wanted: 'busy',
	unmonitored: 'muted',
	upcoming: 'muted',
	downloading: 'busy',
	importing: 'busy',
	imported: 'busy',
	partial: 'busy',
	available: 'ok',
	complete: 'ok',
	removed: 'muted'
};

export const problemLabel: Record<Problem, MessageKey> = {
	request_failed: 'titles.problem.request_failed',
	import_blocked: 'titles.problem.import_blocked',
	queue_warning: 'titles.problem.queue_warning',
	download_failed: 'titles.problem.download_failed',
	stalled: 'titles.problem.stalled'
};

/** A blocked import waits on a person; the rest went wrong. */
export const problemTone: Record<Problem, Tone> = {
	request_failed: 'danger',
	import_blocked: 'warn',
	queue_warning: 'warn',
	download_failed: 'danger',
	stalled: 'danger'
};

export const stageLabel: Record<TrackStage, MessageKey> = {
	requested: 'titles.stage.requested',
	approved: 'titles.stage.approved',
	found: 'titles.stage.found',
	downloading: 'titles.stage.downloading',
	imported: 'titles.stage.imported',
	available: 'titles.stage.available',
	subtitles: 'titles.stage.subtitles'
};

export const stepStateLabel: Record<StepState, MessageKey> = {
	done: 'titles.step.done',
	current: 'titles.step.current',
	pending: 'titles.step.pending',
	skipped: 'titles.step.skipped',
	failed: 'titles.step.failed'
};

/** The word of the step a title is at, where "running" would claim that something happens:
 * it may wait for a person, or just not be there. */
const currentLabel: Partial<Record<TrackStage, MessageKey>> = {
	approved: 'titles.step.waitingApproval',
	found: 'titles.step.searching',
	downloading: 'titles.step.loading',
	imported: 'titles.step.importing',
	available: 'titles.step.notInJellyfin',
	subtitles: 'titles.step.subtitlesMissing'
};

export function stepLabel(stage: TrackStage, state: StepState): MessageKey {
	return (state === 'current' && currentLabel[stage]) || stepStateLabel[state];
}

export const kindLabel: Record<TitleKind, MessageKey> = {
	movie: 'titles.kind.movie',
	series: 'titles.kind.series'
};

export interface Badge {
	label: MessageKey;
	tone: Tone;
}

/** The one tag of a title: its problem if it is stuck, otherwise its status. */
export function titleBadge(title: Pick<Title, 'status' | 'problem'>): Badge {
	if (title.problem)
		return { label: problemLabel[title.problem], tone: problemTone[title.problem] };
	return { label: statusLabel[title.status], tone: statusTone[title.status] };
}

/** The filters of the list, as a person thinks of them, each a set of statuses. */
export const statusGroups = {
	waiting: ['requested', 'approved', 'wanted', 'upcoming'],
	loading: ['downloading', 'importing', 'imported'],
	there: ['partial', 'available', 'complete'],
	idle: ['declined', 'unmonitored']
} as const satisfies Record<string, readonly TitleStatus[]>;
export type StatusGroup = keyof typeof statusGroups;

/** `S02E05`, two digits like Sonarr writes them. */
export function episodeCode(season: number, episode: number): string {
	return `S${String(season).padStart(2, '0')}E${String(episode).padStart(2, '0')}`;
}

/**
 * Episodes in short: runs in a row become `S02E05–E10`, several runs are joined by commas.
 * Empty for no episodes.
 */
export function episodeRange(episodes: readonly EpisodeRef[]): string {
	const sorted = [...episodes].sort(
		(a, b) => a.season_number - b.season_number || a.episode_number - b.episode_number
	);
	const runs: [EpisodeRef, EpisodeRef][] = [];
	for (const episode of sorted) {
		const last = runs.at(-1);
		if (
			last &&
			last[1].season_number === episode.season_number &&
			episode.episode_number - last[1].episode_number <= 1
		) {
			last[1] = episode;
		} else {
			runs.push([episode, episode]);
		}
	}
	return runs
		.map(([first, end]) => {
			const start = episodeCode(first.season_number, first.episode_number);
			if (end.episode_number === first.episode_number) return start;
			return `${start}–E${String(end.episode_number).padStart(2, '0')}`;
		})
		.join(', ');
}
