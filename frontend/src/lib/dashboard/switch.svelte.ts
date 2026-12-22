import type { UserInfo } from '#lib/api/auth.ts';
import type { DashboardSettings } from '#lib/api/dashboard.ts';
import { getSection } from '#lib/api/settings.ts';

/*
 * Whether the page "Gesamtübersicht" is switched on (Einstellungen → Verbindungen): the side
 * navigation shows its entry only then (`shown` in ../admin/pages/dashboard.ts). The setting is
 * read once per login; the form of the switch tells when it was saved, so the entry comes and
 * goes without loading the page again. Readers and the API key cannot read the settings: for
 * them the page stays out (it is for admins only).
 */

type Who = UserInfo | null | undefined;

const known = $state<{ login: string | null; on: boolean }>({ login: null, on: false });
let loading: Promise<void> | null = null;

/** Whether the page is switched on, as far as it is known. */
export const dashboardSwitch = {
	get on(): boolean {
		return known.on;
	}
};

async function read(login: string): Promise<void> {
	try {
		const section = await getSection<DashboardSettings>('dashboard');
		if (known.login === login) known.on = section.enabled === true;
	} catch {
		// Without an answer the entry stays out; the page opens by its address all the same.
		if (known.login === login) loading = null;
	}
}

/** Read the switch for the person logged in, once per login (`null`: nobody, or nobody who may). */
export function loadDashboardSwitch(user: Who): Promise<void> {
	const login = user?.name ?? null;
	if (login !== known.login) {
		known.login = login;
		known.on = false;
		loading = null;
	}
	if (login === null) return Promise.resolve();
	loading ??= read(login);
	return loading;
}

/** The switch was saved: the entry follows at once. */
export function setDashboardSwitch(on: boolean): void {
	known.on = on;
}
