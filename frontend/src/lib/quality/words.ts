/**
 * How the page "Qualität" names what the services report, kept apart from the components so it
 * can be tested on its own (docs/qualitaet.md).
 */
import type {
	Change,
	QualityApplied,
	QualityPlan,
	QualityService,
	OutcomeState,
	ServiceCheck
} from '#lib/api/quality.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

/** The services the rules are written to, in the order the page lists them. */
export const qualityServices: readonly QualityService[] = ['radarr', 'sonarr', 'bazarr'];

/**
 * The profiles the other titles are on, the most titles first: "HD-1080p: 3, Any: 2, none: 1".
 * `none` is what stands for a title without a profile (the API's empty name).
 */
export function profilesSentence(byProfile: Record<string, number>, none: string): string {
	return Object.entries(byProfile)
		.filter(([, count]) => count > 0)
		.sort(([a, x], [b, y]) => y - x || a.localeCompare(b))
		.map(([name, count]) => `${name || none}: ${count}`)
		.join(', ');
}

export function stateLabel(state: OutcomeState): MessageKey {
	return `quality.state.${state}`;
}

export const stateTone: Record<OutcomeState, Tone> = {
	done: 'ok',
	unchanged: 'muted',
	skipped: 'muted',
	failed: 'danger'
};

export function changeLabel(change: Change): MessageKey {
	return `quality.change.${change}`;
}

/** Why a service was left out; `null` for a reason this page does not know. */
export function reasonLabel(reason: string | null): MessageKey | null {
	return reason === 'no_connection' || reason === 'no_languages'
		? `quality.reason.${reason}`
		: null;
}

/** What the line of a service in the status says. */
export type ServiceState = 'not_connected' | 'error' | 'ready' | 'no_profile';

export function serviceState(check: ServiceCheck): ServiceState {
	if (!check.connected) return 'not_connected';
	if (check.error !== null) return 'error';
	return check.profile_id === null ? 'no_profile' : 'ready';
}

export const serviceTone: Record<ServiceState, Tone> = {
	not_connected: 'muted',
	error: 'danger',
	ready: 'ok',
	no_profile: 'warn'
};

export function serviceLabel(state: ServiceState): MessageKey {
	return `quality.service.${state}`;
}

export interface MoveRow {
	service: QualityService;
	/** Titles that are not on the profile. */
	count: number;
	total: number;
}

/** The services that have titles to move, in the order of the page. */
export function moveRows(plan: QualityPlan): MoveRow[] {
	return qualityServices.flatMap((service) => {
		const counts = plan.services[service];
		return counts && counts.to_move > 0
			? [{ service, count: counts.to_move, total: counts.total }]
			: [];
	});
}

export function moveTotal(plan: QualityPlan): number {
	return moveRows(plan).reduce((sum, row) => sum + row.count, 0);
}

/** What was moved, per service that moved something. */
export function movedParts(applied: QualityApplied): { service: QualityService; count: number }[] {
	return qualityServices.flatMap((service) => {
		const count = applied.moved[service] ?? 0;
		return count > 0 ? [{ service, count }] : [];
	});
}
