import { dictionaries } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import {
	anyRoute,
	collect,
	groupEntries,
	forReaders,
	isOn,
	navGroups,
	readerGroups,
	readerMayOpen,
	settingsTabs,
	sortTabs,
	visible,
	type NavEntry,
	type NavGroup,
	type SettingsTab
} from './pages.ts';

const icon = (() => null) as unknown as NavEntry['icon'];

/** Routes that do not exist yet stand in for the pages still to come. */
function entry(route: string, group: NavEntry['group'], order: number): NavEntry {
	return { route: route as NavEntry['route'], label: 'nav.overview', icon, group, order };
}

function tab(route: string, order: number): SettingsTab {
	return { route: route as SettingsTab['route'], label: 'settings.tab.general', order };
}

describe('groupEntries', () => {
	it('puts the entries into the groups, in the fixed order of the groups', () => {
		const groups = groupEntries([
			entry('/settings', 'management', 90),
			entry('/titles', 'media', 20),
			entry('/', 'start', 10),
			entry('/system', 'operation', 90)
		]);

		expect(groups.map((group) => group.id)).toEqual(['start', 'media', 'operation', 'management']);
		expect(groups.map((group) => group.label)).toEqual([
			null,
			'nav.group.media',
			'nav.group.operation',
			'nav.group.management'
		]);
	});

	it('sorts inside a group by order, and by route where two share one', () => {
		const [media] = groupEntries([
			entry('/subtitles', 'media', 40),
			entry('/titles', 'media', 20),
			entry('/requests', 'media', 10),
			entry('/calendar', 'media', 20)
		]);

		expect(media.entries.map((item) => item.route)).toEqual([
			'/requests',
			'/calendar',
			'/titles',
			'/subtitles'
		]);
	});

	it('leaves a group without entries out', () => {
		expect(groupEntries([entry('/', 'start', 10)]).map((group) => group.id)).toEqual(['start']);
		expect(groupEntries([])).toEqual([]);
	});
});

describe('sortTabs', () => {
	it('orders the tabs of the settings', () => {
		const tabs = sortTabs([
			tab('/settings/security', 30),
			tab('/settings/notifications', 40),
			tab('/settings/general', 10),
			tab('/settings/connections', 20)
		]);

		expect(tabs.map((item) => item.route)).toEqual([
			'/settings/general',
			'/settings/connections',
			'/settings/security',
			'/settings/notifications'
		]);
	});
});

describe('collect', () => {
	it('takes what the files of a folder export, so a new file joins by itself', () => {
		const files = {
			'./pages/system.ts': entry('/system', 'operation', 90),
			'./pages/activity.ts': entry('/activity', 'operation', 10)
		};

		expect(collect<NavEntry>(files).map((item) => item.route)).toEqual(['/activity', '/system']);
	});

	it('refuses a file without a default export', () => {
		expect(() => collect({ './pages/broken.ts': undefined })).toThrow('./pages/broken.ts');
		expect(() => collect({ './pages/broken.ts': { label: 'x' } })).toThrow('./pages/broken.ts');
	});

	it('refuses two files with the same route', () => {
		const files = {
			'./tabs/a.ts': tab('/settings/general', 10),
			'./tabs/b.ts': tab('/settings/general', 20)
		};

		expect(() => collect(files)).toThrow('/settings/general');
	});
});

describe('the pages of the app', () => {
	const entries = navGroups.flatMap((group) => group.entries);

	it('are overview, combined overview, requests, films & series, calendar, subtitles, playbacks, interventions, activity, cleanup, shrinking, statistics, system and settings', () => {
		expect(navGroups.map((group) => [group.id, group.entries.map((item) => item.route)])).toEqual([
			['start', ['/', '/dashboard']],
			['media', ['/requests', '/titles', '/calendar', '/subtitles', '/playback', '/suggestions']],
			['operation', ['/problems', '/activity', '/cleanup', '/transcoding', '/stats', '/system']],
			['management', ['/settings']]
		]);
	});

	it('have the tabs of the settings in their order, "Allgemein" first', () => {
		expect(settingsTabs.map((item) => item.route)).toEqual([
			'/settings/general',
			'/settings/connections',
			'/settings/security',
			'/settings/people',
			'/settings/notifications',
			'/settings/interventions',
			'/settings/quality',
			'/settings/transcoding',
			'/settings/hermes',
			'/settings/ai',
			'/settings/playback',
			'/settings/cleanup'
		]);
	});

	it('name every entry and every tab in German and English', () => {
		const labels = [
			...[...entries, ...settingsTabs].map((item) => item.label),
			...entries.flatMap((item) => (item.badge ? [item.badge.label] : []))
		];
		const headings = navGroups.flatMap((group) => (group.label ? [group.label] : []));

		for (const key of [...labels, ...headings]) {
			expect(dictionaries.de[key], key).toBeTruthy();
			expect(dictionaries.en[key], key).toBeTruthy();
		}
	});

	it('show a reader everything but playbacks, cleanup, system and settings', () => {
		expect(
			readerGroups.map((group) => [group.id, group.entries.map((item) => item.route)])
		).toEqual([
			['start', ['/']],
			['media', ['/requests', '/titles', '/calendar', '/subtitles']],
			['operation', ['/problems', '/activity', '/stats']]
		]);
	});

	it('keep the tabs below /settings/', () => {
		for (const item of settingsTabs) expect(item.route.startsWith('/settings/')).toBe(true);
	});

	it('give every entry an icon', () => {
		for (const item of entries) expect(item.icon, item.route).toBeTypeOf('function');
	});
});

describe('forReaders', () => {
	it('keeps the entries for readers and drops a group left empty', () => {
		const groups = groupEntries([
			{ ...entry('/', 'start', 10), readers: true },
			{ ...entry('/titles', 'media', 20), readers: true },
			entry('/playback', 'media', 50),
			entry('/settings', 'management', 90)
		]);

		expect(forReaders(groups).map((group) => [group.id, group.entries.length])).toEqual([
			['start', 1],
			['media', 1]
		]);
	});
});

describe('visible', () => {
	it('keeps an entry without a switch and drops one whose switch is off, and a group left empty', () => {
		let on = false;
		const groups = groupEntries([
			entry('/', 'start', 10),
			{ ...entry('/dashboard', 'start', 20), shown: () => on },
			{ ...entry('/archive', 'media', 10), shown: () => on }
		]);

		expect(visible(groups).map((group) => group.entries.map((item) => item.route))).toEqual([
			['/']
		]);

		on = true;
		expect(visible(groups).map((group) => group.entries.map((item) => item.route))).toEqual([
			['/', '/dashboard'],
			['/archive']
		]);
	});

	it('leaves the groups as they are where nothing has a switch', () => {
		expect(visible(readerGroups)).toEqual(readerGroups);
	});

	it('keeps the combined overview out of the navigation until it is switched on, and away from readers', () => {
		const entries = (groups: readonly NavGroup[]) =>
			groups.flatMap((group) => group.entries.map((item) => item.route));

		expect(entries(visible(navGroups))).not.toContain('/dashboard');
		expect(entries(readerGroups)).not.toContain('/dashboard');
		expect(entries(navGroups)).toContain('/dashboard');
	});
});

describe('readerMayOpen', () => {
	it('opens the pages for readers and the pages below them, nothing else', () => {
		expect(readerMayOpen('/')).toBe(true);
		expect(readerMayOpen('/titles')).toBe(true);
		expect(readerMayOpen('/titles/12')).toBe(true);
		expect(readerMayOpen('/requests/')).toBe(true);
		expect(readerMayOpen('/playback')).toBe(false);
		expect(readerMayOpen('/settings/people')).toBe(false);
		expect(readerMayOpen('/system')).toBe(false);
		expect(readerMayOpen('/dashboard')).toBe(false);
		expect(readerMayOpen('/cleanup')).toBe(false);
		expect(readerMayOpen('/setup')).toBe(false);
	});

	it('takes the base path into account', () => {
		expect(readerMayOpen('/filmarr/titles/3', readerGroups, '/filmarr')).toBe(true);
		expect(readerMayOpen('/filmarr', readerGroups, '/filmarr')).toBe(true);
		expect(readerMayOpen('/filmarr/system', readerGroups, '/filmarr')).toBe(false);
	});
});

describe('isOn', () => {
	it('counts the page itself and the pages below it', () => {
		expect(isOn('/settings', '/settings')).toBe(true);
		expect(isOn('/settings/security', '/settings')).toBe(true);
		expect(isOn('/settings/', '/settings')).toBe(true);
		expect(isOn('/settings-old', '/settings')).toBe(false);
		expect(isOn('/system', '/settings')).toBe(false);
	});

	it('counts only the page itself where asked, so the start page is not always on', () => {
		expect(isOn('/', '/', true)).toBe(true);
		expect(isOn('/system', '/', true)).toBe(false);
		expect(isOn('/login/', '/login', true)).toBe(true);
		expect(isOn('/login/x', '/login', true)).toBe(false);
	});
});

describe('anyRoute', () => {
	it('hands the route on as it is', () => {
		expect(anyRoute('/system')).toBe('/system');
	});
});
