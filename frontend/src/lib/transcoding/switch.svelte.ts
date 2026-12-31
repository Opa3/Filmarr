import type { UserInfo } from '#lib/api/auth.ts';
import { getSection } from '#lib/api/settings.ts';
import type { TranscodingSettings } from '#lib/api/transcoding.ts';

/*
 * Whether converting with Tdarr is switched on (Einstellungen → Verkleinern): the side
 * navigation shows the page only then (`shown` in ../admin/pages/transcoding.ts). The setting is
 * read once per login; its form tells when it was saved. Readers and the API key cannot read
 * the settings: for them the page stays out (it is for admins only).
 */

type Who = UserInfo | null | undefined;

const known = $state<{ login: string | null; on: boolean }>({ login: null, on: false });
let loading: Promise<void> | null = null;

/** Whether the page is switched on, as far as it is known. */
export const transcodingSwitch = {
	get on(): boolean {
		return known.on;
	}
};

async function read(login: string): Promise<void> {
	try {
		const section = await getSection<TranscodingSettings>('transcoding');
		if (known.login === login) known.on = section.enabled === true;
	} catch {
		// Without an answer the entry stays out; the page opens by its address all the same.
		if (known.login === login) loading = null;
	}
}

/** Read the switch for the person logged in, once per login (`null`: nobody, or nobody who may). */
export function loadTranscodingSwitch(user: Who): Promise<void> {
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
export function setTranscodingSwitch(on: boolean): void {
	known.on = on;
}
