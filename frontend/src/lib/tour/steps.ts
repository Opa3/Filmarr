/**
 * The tour through the pages (docs/einfuehrung.md). A step names its page and the part of it to
 * point at; `Tour.svelte` goes there, highlights the part and shows the text next to it.
 *
 * A part is marked in the page with `data-tour="name"`. Several elements may carry the same
 * name (the navigation exists twice, for wide and for narrow screens): the first visible one
 * counts. A step whose part is not on the page still shows, in the middle of the screen.
 */
import type { StaticRoute } from '#lib/admin/pages.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

export type TourRoute =
	| '/'
	| '/playback'
	| '/problems'
	| '/requests'
	| '/settings/connections'
	| '/subtitles'
	| '/titles';

export interface TourStep {
	id: string;
	/** The page of the step; the tour goes there. Without one it stays where it is. */
	route?: TourRoute;
	/** `data-tour` names in order of preference. None: the card shows in the middle. */
	targets?: readonly string[];
	title: MessageKey;
	text: MessageKey;
}

/**
 * The name an entry of the navigation carries: `nav-overview` for the start page, else the
 * route without its slashes (`nav-problems`, `nav-settings`).
 */
export function navMark(route: StaticRoute): string {
	return route === '/' ? 'nav-overview' : `nav-${route.slice(1).replaceAll('/', '-')}`;
}

/** The parts of a step: a part of the page first, its entry in the navigation after it. */
function at(route: TourRoute & StaticRoute, ...parts: string[]): readonly string[] {
	return [...parts, navMark(route)];
}

/**
 * The pages someone looks at every day: first what waits on them, then the media pages in the
 * order of the navigation, the settings last.
 */
export const tourSteps: readonly TourStep[] = [
	{ id: 'welcome', title: 'tour.welcome.title', text: 'tour.welcome.text' },
	{
		id: 'overview',
		route: '/',
		targets: at('/', 'overview-numbers'),
		title: 'tour.overview.title',
		text: 'tour.overview.text'
	},
	{
		id: 'problems',
		route: '/problems',
		targets: at('/problems'),
		title: 'tour.problems.title',
		text: 'tour.problems.text'
	},
	{
		id: 'requests',
		route: '/requests',
		targets: at('/requests'),
		title: 'tour.requests.title',
		text: 'tour.requests.text'
	},
	{
		id: 'titles',
		route: '/titles',
		targets: at('/titles'),
		title: 'tour.titles.title',
		text: 'tour.titles.text'
	},
	{
		id: 'subtitles',
		route: '/subtitles',
		targets: at('/subtitles'),
		title: 'tour.subtitles.title',
		text: 'tour.subtitles.text'
	},
	{
		id: 'playback',
		route: '/playback',
		targets: at('/playback'),
		title: 'tour.playback.title',
		text: 'tour.playback.text'
	},
	{
		id: 'settings',
		route: '/settings/connections',
		targets: ['settings-tabs', navMark('/settings')],
		title: 'tour.settings.title',
		text: 'tour.settings.text'
	},
	{ id: 'done', targets: ['account'], title: 'tour.done.title', text: 'tour.done.text' }
];

/** Same page, with or without a slash at the end. */
export function samePage(pathname: string, route: string): boolean {
	const trim = (value: string): string => (value.length > 1 ? value.replace(/\/+$/, '') : value);
	return trim(pathname) === trim(route);
}
