import { hasSeen, markSeen, whenSettled } from '#lib/account/account.svelte.ts';
import type { UserInfo } from '#lib/api/auth.ts';
import { untrack } from 'svelte';
import { tourSteps, type TourStep } from './steps.ts';

type Who = UserInfo | null | undefined;

interface Running {
	user: Who;
	index: number;
}

let running = $state.raw<Running | null>(null);

/** Offered since the page was loaded. Keeps the tour from coming back at once where the account
 * cannot remember that it was seen (the API key has none). */
let offered: string | null = null;

/**
 * The tour that is showing, if any (docs/einfuehrung.md). `Tour.svelte` in the root layout draws
 * it. "Seen" is kept at the account, not in the browser (`lib/account`).
 */
export const tour = {
	get running(): Running | null {
		return running;
	},

	get steps(): readonly TourStep[] {
		return tourSteps;
	},

	get step(): TourStep | null {
		return running ? (tourSteps[running.index] ?? null) : null;
	},

	/** Start from the beginning, also for someone who has seen it. */
	start(user: Who): void {
		running = { user, index: 0 };
	},

	/** Start the tour for someone who has not seen it. It waits for the account to say so. */
	offer(user: Who): void {
		const login = user?.name ?? null;
		if (login === null || offered === login || untrack(() => running) !== null) return;
		offered = login;
		if (hasSeen('tour', user)) return;
		void whenSettled(user).then(() => {
			if (!hasSeen('tour', user) && running === null) tour.start(user);
		});
	},

	next(): void {
		if (!running) return;
		if (running.index >= tourSteps.length - 1) tour.end();
		else running = { ...running, index: running.index + 1 };
	},

	back(): void {
		if (running && running.index > 0) running = { ...running, index: running.index - 1 };
	},

	/** Finished or skipped: either way it does not offer itself again. */
	end(): void {
		if (!running) return;
		markSeen('tour', running.user);
		running = null;
	}
};
