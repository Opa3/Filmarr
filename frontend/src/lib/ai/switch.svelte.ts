import type { UserInfo } from '#lib/api/auth.ts';
import { getSection } from '#lib/api/settings.ts';

/*
 * Whether an AI feature is switched on (Einstellungen → KI): the page "Vorschläge" and the
 * button "Rat der KI" on an intervention show only then. The switch is read once per login;
 * the form of the switch tells when it was saved, so the feature comes and goes without
 * loading the page again. Readers and the API key cannot read the settings: for them the
 * feature stays out (both are for admins only, the history and the services are behind them).
 */

type Who = UserInfo | null | undefined;

/** The switch of one settings section that has an `enabled` field. */
function createSwitch(section: string) {
	const known = $state<{ login: string | null; on: boolean }>({ login: null, on: false });
	let loading: Promise<void> | null = null;

	async function read(login: string): Promise<void> {
		try {
			const values = await getSection<{ enabled?: boolean }>(section);
			if (known.login === login) known.on = values.enabled === true;
		} catch {
			// Without an answer the feature stays out; the next load tries again.
			if (known.login === login) loading = null;
		}
	}

	return {
		/** Whether the feature is on, as far as it is known. */
		flag: {
			get on(): boolean {
				return known.on;
			}
		},
		/** Read the switch for the person logged in, once per login (`null`: nobody, or nobody who may). */
		load(user: Who): Promise<void> {
			const login = user?.name ?? null;
			if (login !== known.login) {
				known.login = login;
				known.on = false;
				loading = null;
			}
			if (login === null) return Promise.resolve();
			loading ??= read(login);
			return loading;
		},
		/** The switch was saved: the feature follows at once. */
		set(on: boolean): void {
			known.on = on;
		}
	};
}

const suggestions = createSwitch('suggestions');
/** The page "Vorschläge" (FP-23.1): the side navigation shows its entry only when it is on. */
export const suggestionsSwitch = suggestions.flag;
export const loadSuggestionsSwitch = suggestions.load;
export const setSuggestionsSwitch = suggestions.set;

const advice = createSwitch('advice');
/** The button "Rat der KI" on an intervention (FP-23.2). */
export const adviceSwitch = advice.flag;
export const loadAdviceSwitch = advice.load;
export const setAdviceSwitch = advice.set;
