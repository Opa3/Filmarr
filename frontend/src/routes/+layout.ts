import { redirect } from '@sveltejs/kit';
import { resolve } from '$app/paths';
import { getAuthStatus, redirectFor, type AuthStatus } from '#lib/api/auth.ts';
import { applyRole } from '#lib/auth/access.svelte.ts';
import type { LayoutLoad } from './$types';

// Single-page app: everything is rendered in the browser, the backend only serves static files.
export const ssr = false;
export const prerender = false;

export const load: LayoutLoad = async ({ url, fetch }) => {
	let auth: AuthStatus | null = null;
	try {
		auth = await getAuthStatus(fetch);
	} catch {
		// Filmarr cannot be reached: the frame and the login page say so.
	}

	// Nobody gets in without a login: every page but the login page needs one.
	const target = redirectFor(auth, url, resolve('/login'));
	if (target !== null) redirect(307, target);
	applyRole(auth?.user?.role);
	return { auth };
};
