/**
 * The pages of the admin area in one place. Nobody edits a list here: a page of the side
 * navigation brings one small file in ./pages/, a page of the settings one in ./tabs/, and they
 * are found by themselves (docs/oberflaeche.md). The side navigation draws its groups from
 * here, the settings their tabs, and the jump box ("Suchen oder springen") its targets.
 */
import type { MessageKey } from '#lib/i18n/translate.ts';
import type { LucideIcon } from '@lucide/svelte';
import type { RouteId, RouteParams } from '$app/types';

/** A route without parameters: one a link can name as it is. A typo fails `pnpm check`. */
export type StaticRoute = {
	[Route in RouteId]: RouteParams<Route> extends Record<string, never> ? Route : never;
}[RouteId];

/**
 * A `StaticRoute` in the shape `resolve()` takes: `resolve(anyRoute(entry.route))`.
 *
 * `resolve` wants to know which route it gets, to ask for that route's parameters. Told only
 * "one of the static routes", it works while the app has few pages and stops compiling once
 * there are more than 25 (TypeScript then no longer compares the cases one by one). A static
 * route has no parameters, so each of them resolves exactly like the start page.
 */
export function anyRoute(route: StaticRoute): '/' {
	return route as '/';
}

/** The groups of the side navigation, in their order. */
export const navGroupIds = ['start', 'media', 'operation', 'management'] as const;
export type NavGroupId = (typeof navGroupIds)[number];

/** The first group has no heading: the overview stands on its own. */
const groupLabels: Record<NavGroupId, MessageKey | null> = {
	start: null,
	media: 'nav.group.media',
	operation: 'nav.group.operation',
	management: 'nav.group.management'
};

/**
 * A number next to an entry, such as what waits on a person. The layout follows it while
 * someone is logged in.
 */
export interface NavBadge {
	/** `0` or `null`: no number is shown. */
	readonly count: number | null;
	/** What a screen reader says for the number: a message with `{count}`. */
	readonly label: MessageKey;
	/** Keep the number current until the returned function is called. */
	follow(): () => void;
}

/** What a file in ./pages/ exports as its default: one entry of the side navigation. */
export interface NavEntry {
	route: StaticRoute;
	label: MessageKey;
	icon: LucideIcon;
	group: NavGroupId;
	/** Place inside the group, lower comes first. Leave gaps for the pages still to come. */
	order: number;
	badge?: NavBadge;
	/**
	 * Readers (FP-22.3) see the page too. Only for a page whose reads the API lets a reader make
	 * (`READER_ROUTES` in backend/src/filmarr/api/security.py) and that hides its buttons from a
	 * reader (`access.readOnly`). Left out: for admins only.
	 */
	readers?: boolean;
	/**
	 * Whether the entry is in the navigation right now. Left out: always. A page that has to be
	 * switched on in the settings answers with the switch; it reads state of Svelte, so the
	 * navigation follows it (`visible`). The page itself opens by its address all the same.
	 */
	shown?: () => boolean;
}

/** What a file in ./tabs/ exports as its default: one page of the settings. */
export interface SettingsTab {
	/** A page below `/settings/`. */
	route: StaticRoute;
	label: MessageKey;
	/** Place in the row of tabs, lower comes first. */
	order: number;
}

export interface NavGroup {
	id: NavGroupId;
	label: MessageKey | null;
	entries: readonly NavEntry[];
}

/**
 * The default exports of the files of one folder, as `import.meta.glob` finds them. A file
 * without a default export or a route used twice is a mistake that should not go unseen: it
 * stops the build and the tests instead of dropping an entry quietly.
 */
export function collect<Entry extends { route: string }>(files: Record<string, unknown>): Entry[] {
	const entries: Entry[] = [];
	const seen = new Map<string, string>();
	for (const path of Object.keys(files).sort()) {
		const entry = files[path] as Entry | undefined;
		if (!entry || typeof entry !== 'object' || typeof entry.route !== 'string') {
			throw new Error(`${path} has no default export with a route`);
		}
		const other = seen.get(entry.route);
		if (other) throw new Error(`${path} and ${other} both name the route ${entry.route}`);
		seen.set(entry.route, path);
		entries.push(entry);
	}
	return entries;
}

function inOrder<Entry extends { route: string; order: number }>(
	entries: readonly Entry[]
): Entry[] {
	return [...entries].sort((a, b) => a.order - b.order || a.route.localeCompare(b.route));
}

/** The entries in their groups; a group without entries is left out. */
export function groupEntries(entries: readonly NavEntry[]): NavGroup[] {
	return navGroupIds
		.map((id) => ({
			id,
			label: groupLabels[id],
			entries: inOrder(entries.filter((entry) => entry.group === id))
		}))
		.filter((group) => group.entries.length > 0);
}

/** The tabs of the settings in their order. */
export function sortTabs(tabs: readonly SettingsTab[]): SettingsTab[] {
	return inOrder(tabs);
}

// Helpers in these folders begin with `_`, like everywhere else in Filmarr.
const pageFiles = import.meta.glob(['./pages/*.ts', '!./pages/_*.ts', '!./pages/*.spec.ts'], {
	eager: true,
	import: 'default'
});
const tabFiles = import.meta.glob(['./tabs/*.ts', '!./tabs/_*.ts', '!./tabs/*.spec.ts'], {
	eager: true,
	import: 'default'
});

export const navGroups: readonly NavGroup[] = groupEntries(collect<NavEntry>(pageFiles));
export const settingsTabs: readonly SettingsTab[] = sortTabs(collect<SettingsTab>(tabFiles));

/** The groups with only the entries a reader sees. */
export function forReaders(groups: readonly NavGroup[]): NavGroup[] {
	return groups
		.map((group) => ({ ...group, entries: group.entries.filter((entry) => entry.readers) }))
		.filter((group) => group.entries.length > 0);
}

export const readerGroups: readonly NavGroup[] = forReaders(navGroups);

/** The groups with only the entries that are `shown` now; a group left empty goes. */
export function visible(groups: readonly NavGroup[]): NavGroup[] {
	return groups
		.map((group) => ({
			...group,
			entries: group.entries.filter((entry) => entry.shown?.() ?? true)
		}))
		.filter((group) => group.entries.length > 0);
}

/**
 * Whether a reader may open `pathname`: a page of `groups` or one below it (a title of the list
 * of titles). `base` is what `resolve` puts before a route.
 */
export function readerMayOpen(
	pathname: string,
	groups: readonly NavGroup[] = readerGroups,
	base = ''
): boolean {
	return groups.some((group) =>
		group.entries.some((entry) => isOn(pathname, `${base}${entry.route}`, entry.route === '/'))
	);
}

/**
 * Whether the address `pathname` shows the page at `base` or one below it, so that its entry is
 * the active one. `exact`: only the page itself counts (the start page, a tab of the settings).
 */
export function isOn(pathname: string, base: string, exact = false): boolean {
	const path = pathname.replace(/\/+$/, '');
	const page = base.replace(/\/+$/, '');
	return path === page || (!exact && path.startsWith(`${page}/`));
}
