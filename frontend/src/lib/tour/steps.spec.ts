import { navGroups, settingsTabs } from '#lib/admin/pages.ts';
import { dictionaries } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import { navMark, samePage, tourSteps } from './steps.ts';

const navRoutes = navGroups.flatMap((group) => group.entries.map((entry) => entry.route));

describe('the tour', () => {
	it('shows the pages of every day, between a welcome and an end', () => {
		expect(tourSteps.map((step) => step.id)).toEqual([
			'welcome',
			'overview',
			'problems',
			'requests',
			'titles',
			'subtitles',
			'playback',
			'settings',
			'done'
		]);
	});

	it('goes only to pages the app has', () => {
		const settings = settingsTabs.map((tab) => tab.route as string);
		for (const step of tourSteps) {
			if (!step.route) continue;
			const known = (navRoutes as string[]).includes(step.route) || settings.includes(step.route);
			expect(known, step.id).toBe(true);
		}
	});

	it('points at the entry of the page in the navigation when the page has no part of its own', () => {
		const marks = new Set(navRoutes.map(navMark));
		for (const step of tourSteps) {
			if (!step.route) continue;
			const fallback = step.targets?.at(-1) ?? '';
			expect(marks.has(fallback), `${step.id}: ${fallback}`).toBe(true);
		}
	});

	it('has every text in both languages', () => {
		for (const step of tourSteps) {
			for (const locale of ['de', 'en'] as const) {
				expect(dictionaries[locale][step.title], `${locale} ${step.title}`).toBeTruthy();
				expect(dictionaries[locale][step.text], `${locale} ${step.text}`).toBeTruthy();
			}
		}
	});
});

describe('navMark', () => {
	it('names the start page and the others by their route', () => {
		expect(navMark('/')).toBe('nav-overview');
		expect(navMark('/problems')).toBe('nav-problems');
		expect(navMark('/settings')).toBe('nav-settings');
	});

	it('gives every entry of the navigation a name of its own', () => {
		const marks = navRoutes.map(navMark);
		expect(new Set(marks).size).toBe(marks.length);
	});
});

describe('samePage', () => {
	it('does not mind a slash at the end', () => {
		expect(samePage('/titles/', '/titles')).toBe(true);
		expect(samePage('/', '/')).toBe(true);
		expect(samePage('/titles/7', '/titles')).toBe(false);
	});
});
