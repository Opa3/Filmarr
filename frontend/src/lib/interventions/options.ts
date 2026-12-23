/**
 * How the pages name an intervention and its options, and what an option needs before it runs
 * (docs/eingriffe.md). Kept apart from the components so it can be tested on its own.
 */
import type {
	Failure,
	Intervention,
	InterventionKind,
	InterventionOption,
	InterventionState
} from '#lib/api/interventions.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey, Text } from '#lib/i18n/translate.ts';

export function kindLabel(kind: InterventionKind): MessageKey {
	return `interventions.kind.${kind}`;
}

/** `danger`: something went wrong; `warn`: it waits on a person. */
export const kindTone: Record<InterventionKind, Tone> = {
	import_blocked: 'warn',
	download_failed: 'danger',
	stalled: 'warn',
	not_found: 'warn',
	approval: 'warn',
	request_failed: 'danger',
	not_in_jellyfin: 'warn',
	subtitles_missing: 'warn',
	report: 'warn',
	service: 'danger'
};

/** The label of the button: it says what happens. */
export function optionLabel(option: InterventionOption): MessageKey {
	return `interventions.option.${option}`;
}

/** One more sentence on what happens, for the tooltip. */
export function optionHint(option: InterventionOption): MessageKey {
	return `interventions.hint.${option}`;
}

/**
 * What an option needs before it runs: `releases` a hit of the search, `import` a look at the
 * files, `subtitles` a subtitle of the providers, `reason` the reason of a decline, `comment`
 * the answer to a report, `replace` a look at the file that is deleted, `confirm` a second click
 * (the download is removed). `null`: it runs on the click.
 */
export type Step =
	'releases' | 'import' | 'replace' | 'subtitles' | 'reason' | 'comment' | 'confirm';

export function stepOf(option: InterventionOption): Step | null {
	switch (option) {
		case 'other_release':
		case 'pick_release':
			return 'releases';
		case 'import':
			return 'import';
		case 'replace_file':
			return 'replace';
		case 'pick_subtitles':
			return 'subtitles';
		case 'decline':
			return 'reason';
		case 'comment':
			return 'comment';
		case 'remove':
		case 'blocklist_search':
			return 'confirm';
		default:
			return null;
	}
}

/**
 * Whether the first option may stand out as the main button: removing a download alone never
 * does, it is not what the intervention is for, and neither does deleting a file.
 */
export function isLead(option: InterventionOption): boolean {
	return option !== 'remove' && option !== 'replace_file';
}

/** The options shown as buttons, and the ones behind "more". */
export function splitOptions(intervention: Pick<Intervention, 'options' | 'primary'>): {
	shown: InterventionOption[];
	more: InterventionOption[];
} {
	const count = Math.max(0, intervention.primary);
	return {
		shown: intervention.options.slice(0, count),
		more: intervention.options.slice(count)
	};
}

/** Still waiting on a person: open or put off. */
export function isActive(intervention: Pick<Intervention, 'state'>): boolean {
	return intervention.state === 'open' || intervention.state === 'snoozed';
}

function text(data: Record<string, unknown>, key: string): string | null {
	const value = data[key];
	return typeof value === 'string' && value.trim() ? value : null;
}

/** The release of the download the intervention is about, if it has one. */
export function releaseOf(intervention: Pick<Intervention, 'data'>): string | null {
	return text(intervention.data, 'release');
}

const SERVICE_NAMES: Record<string, string> = {
	radarr: 'Radarr',
	sonarr: 'Sonarr',
	seerr: 'Seerr',
	jellyfin: 'Jellyfin',
	bazarr: 'Bazarr',
	prowlarr: 'Prowlarr',
	sabnzbd: 'SABnzbd',
	qbittorrent: 'qBittorrent'
};

/** The service the intervention is about, by its name. */
export function serviceOf(intervention: Pick<Intervention, 'data'>): string | null {
	const service = text(intervention.data, 'service');
	return service ? (SERVICE_NAMES[service] ?? service) : null;
}

/** The sentence of the second click: what is removed. */
export function confirmText(intervention: Intervention, option: InterventionOption): Text {
	const release = releaseOf(intervention);
	if (option === 'blocklist_search') {
		return release
			? {
					key: 'interventions.confirm.blocklist_search',
					params: { release, service: serviceOf(intervention) ?? 'Radarr/Sonarr' }
				}
			: { key: 'interventions.confirm.blocklistAny' };
	}
	return release
		? { key: 'interventions.confirm.remove', params: { release } }
		: { key: 'interventions.confirm.removeAny' };
}

/** The label of the second click. */
export function confirmLabel(option: InterventionOption): MessageKey {
	return option === 'blocklist_search'
		? 'interventions.confirm.blocklistNow'
		: 'interventions.confirm.removeNow';
}

/** What the page says when a decision did not go through, in its own words. */
export function failureText(failure: Failure): Text {
	if (failure.done === 'removed') return { key: 'interventions.failure.removed' };
	if (failure.done === 'file_deleted') return { key: 'interventions.failure.fileDeleted' };
	switch (failure.code) {
		case null:
			return { key: 'interventions.failure.other' };
		case 'refused':
			if (failure.reason === 'wrong_state') return { key: 'interventions.failure.decided' };
			return failure.message
				? { key: 'interventions.failure.refused', params: { message: failure.message } }
				: { key: 'interventions.failure.other' };
		default:
			return { key: `interventions.failure.${failure.code}` };
	}
}

/** `user:mara` → `mara`; `hermes` → `Hermes`. */
export function personOf(actor: string | null): string | null {
	if (!actor) return null;
	if (actor.startsWith('user:')) return actor.slice(5);
	if (actor === 'hermes') return 'Hermes';
	return actor;
}

/** What the page "Eingriffe" shows, kept in the address (`?show=`). */
export const showings = ['open', 'snoozed', 'closed'] as const;
export type Showing = (typeof showings)[number];

export function readShowing(params: Pick<URLSearchParams, 'get'>): Showing {
	const show = params.get('show');
	return (showings as readonly string[]).includes(show ?? '') ? (show as Showing) : 'open';
}

export function statesOf(showing: Showing): InterventionState[] {
	return showing === 'closed' ? ['resolved', 'dismissed'] : [showing];
}

/** An intervention that changed: in the list it stays where it is, unless it left the view. */
export function replaceIn(
	items: readonly Intervention[],
	next: Intervention,
	showing: Showing
): Intervention[] {
	const fits = statesOf(showing).includes(next.state);
	return fits
		? items.map((item) => (item.id === next.id ? next : item))
		: items.filter((item) => item.id !== next.id);
}
