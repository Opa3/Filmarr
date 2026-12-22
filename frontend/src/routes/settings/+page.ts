import { anyRoute, settingsTabs } from '#lib/admin/pages.ts';
import { resolve } from '$app/paths';
import { redirect } from '@sveltejs/kit';
import type { PageLoad } from './$types';

// "Einstellungen" itself has no content: it opens on its first tab.
export const load: PageLoad = () => {
	redirect(307, resolve(anyRoute(settingsTabs[0].route)));
};
