import type { NavBadge } from '#lib/admin/pages.ts';
import { getInterventionSummary } from '#lib/api/interventions.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import { reloadOnLive } from '#lib/live/live.ts';

/**
 * How many interventions are open: the number next to "Eingriffe" in the side navigation. Kept
 * current through the live updates (`problem.*`, `action.*`); a page that decided something
 * calls `refresh()`, because putting off and leaving write no event.
 */
export class InterventionCount implements NavBadge {
	count = $state<number | null>(null);
	readonly label: MessageKey = 'interventions.badge';
	readonly #load: () => Promise<number>;

	constructor(load: () => Promise<number> = async () => (await getInterventionSummary()).open) {
		this.#load = load;
	}

	follow(): () => void {
		void this.refresh();
		return reloadOnLive(() => void this.refresh(), { events: ['problem.', 'action.'] });
	}

	async refresh(): Promise<void> {
		try {
			this.count = await this.#load();
		} catch {
			// The number stays as it was; the next event asks again.
		}
	}
}

export const interventionCount = new InterventionCount();
