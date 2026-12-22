/**
 * The steps of the setup assistant (docs/einfuehrung.md): the services one after the other, in
 * the order in which a request travels through them, then Hermes. A step names the kinds of
 * service it connects; the page draws them with the parts of "Verbindungen".
 */
import type { Connection, ConnectionKind } from '#lib/api/connections.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

export type SetupStepId =
	| 'welcome'
	| 'seerr'
	| 'radarr'
	| 'sonarr'
	| 'jellyfin'
	| 'downloads'
	| 'prowlarr'
	| 'bazarr'
	| 'hermes'
	| 'skill'
	| 'reports'
	| 'done';

export interface SetupStep {
	id: SetupStepId;
	/** Short name in the list of steps. */
	label: MessageKey;
	/** Heading of the step. */
	title: MessageKey;
	/** What the step is about, under the heading. */
	text: MessageKey;
	/** The services this step connects. */
	kinds?: readonly ConnectionKind[];
}

export const setupSteps: readonly SetupStep[] = [
	{
		id: 'welcome',
		label: 'setup.step.welcome',
		title: 'setup.welcome.title',
		text: 'setup.welcome.text'
	},
	{
		id: 'seerr',
		label: 'setup.step.seerr',
		title: 'setup.seerr.title',
		text: 'setup.seerr.text',
		kinds: ['seerr']
	},
	{
		id: 'radarr',
		label: 'setup.step.radarr',
		title: 'setup.radarr.title',
		text: 'setup.radarr.text',
		kinds: ['radarr']
	},
	{
		id: 'sonarr',
		label: 'setup.step.sonarr',
		title: 'setup.sonarr.title',
		text: 'setup.sonarr.text',
		kinds: ['sonarr']
	},
	{
		id: 'jellyfin',
		label: 'setup.step.jellyfin',
		title: 'setup.jellyfin.title',
		text: 'setup.jellyfin.text',
		kinds: ['jellyfin']
	},
	{
		id: 'downloads',
		label: 'setup.step.downloads',
		title: 'setup.downloads.title',
		text: 'setup.downloads.text',
		kinds: ['sabnzbd', 'qbittorrent']
	},
	{
		id: 'prowlarr',
		label: 'setup.step.prowlarr',
		title: 'setup.prowlarr.title',
		text: 'setup.prowlarr.text',
		kinds: ['prowlarr']
	},
	{
		id: 'bazarr',
		label: 'setup.step.bazarr',
		title: 'setup.bazarr.title',
		text: 'setup.bazarr.text',
		kinds: ['bazarr']
	},
	{
		id: 'hermes',
		label: 'setup.step.hermes',
		title: 'setup.hermes.title',
		text: 'setup.hermes.text'
	},
	{
		id: 'skill',
		label: 'setup.step.skill',
		title: 'setup.skill.title',
		text: 'setup.skill.text'
	},
	{
		id: 'reports',
		label: 'setup.step.reports',
		title: 'setup.reports.title',
		text: 'setup.reports.text'
	},
	{
		id: 'done',
		label: 'setup.step.done',
		title: 'setup.done.title',
		text: 'setup.done.text'
	}
];

/** The place of the step named in the address (`?step=`); unknown or missing: the first. */
export function stepIndex(id: string | null): number {
	const index = setupSteps.findIndex((step) => step.id === id);
	return index < 0 ? 0 : index;
}

/** The address of a step: the first has none of its own. */
export function stepSearch(id: SetupStepId): string {
	return id === setupSteps[0].id ? '' : `?step=${id}`;
}

/**
 * How far a step that connects services is: `done` when each of its services has a
 * connection, `some` when one of two has, `open` when none has. `null` for the other steps.
 */
export function stepProgress(
	step: SetupStep,
	connections: readonly Pick<Connection, 'kind'>[]
): 'done' | 'some' | 'open' | null {
	if (!step.kinds) return null;
	const set = step.kinds.filter((kind) => connections.some((item) => item.kind === kind));
	if (set.length === step.kinds.length) return 'done';
	return set.length > 0 ? 'some' : 'open';
}
