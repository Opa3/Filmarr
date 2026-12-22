import { describe, expect, it } from 'vitest';
import { settingsTabs } from '#lib/admin/pages.ts';
import { locales } from '#lib/i18n/translate.ts';
import { buildIndex } from './build.ts';
import { catalog } from './catalog.ts';

const svelte = import.meta.glob<string>('/src/**/*.svelte', {
	query: '?raw',
	import: 'default',
	eager: true
});
const modules = import.meta.glob<string>('/src/lib/**/*.ts', {
	query: '?raw',
	import: 'default',
	eager: true
});
const pages = Object.entries(svelte).filter(([path]) =>
	/^\/src\/routes\/settings\/[^/]+\/\+page\.svelte$/.test(path)
);
const allSource = Object.values(svelte).join('\n');

/** `oidc` → `oidc` for every `export const oidc: SectionDef = { section: 'oidc'`, and the forms
 * of the notifications made by `channel('email', …)`. */
const sectionOf = new Map<string, string>();
for (const source of Object.values(modules)) {
	for (const [, name, own, channel] of source.matchAll(
		/export const (\w+)(?:: SectionDef)? = (?:\{\s*section: '(\w+)'|channel\('(\w+)')/g
	)) {
		sectionOf.set(name, own ?? channel);
	}
}
const channelSections = ['push', 'email', 'matrix', 'ntfy', 'webhook'];

/** The sections of every `<SectionForm def={…}>` in a source; `channelForms[name]` is all channels. */
function shownSections(source: string): { name: string; sections: string[] }[] {
	return [...source.matchAll(/<SectionForm\s+def=\{([\w[\]]+)\}/g)].map(([, name]) => ({
		name,
		sections: name.startsWith('channelForms[')
			? channelSections
			: [sectionOf.get(name) ?? `?${name}`]
	}));
}

const catalogSections = (route: string): string[] =>
	(catalog[route] ?? []).flatMap((part) => ('form' in part ? [part.form.section] : []));

describe('the index of the settings', () => {
	for (const locale of locales) {
		describe(locale, () => {
			const index = buildIndex(locale);

			it('has a page entry for every tab, in the order of the tabs', () => {
				const tabs = index.filter((entry) => entry.kind === 'tab').map((entry) => entry.path);
				expect(tabs).toEqual(settingsTabs.map((tab) => tab.route));
			});

			it('names every entry once', () => {
				const seen = new Set<string>();
				for (const entry of index) {
					expect(seen.has(entry.id), entry.id).toBe(false);
					seen.add(entry.id);
				}
			});

			it('sends every entry to a path of the app, with at most one anchor, once', () => {
				const paths = new Set<string>();
				for (const entry of index) {
					expect(entry.path, entry.id).toMatch(/^\/settings\/[a-z]+(#[A-Za-z0-9_-]+)?$/);
					expect(paths.has(entry.path), entry.path).toBe(false);
					paths.add(entry.path);
				}
			});

			it('has a label and no unfilled place in any text', () => {
				for (const entry of index) {
					expect(entry.label, entry.id).not.toBe('');
					expect(entry.label, entry.id).not.toMatch(/^[a-z]+(\.[A-Za-z]+)+$/);
					for (const text of [entry.label, entry.text, entry.keywords, entry.group]) {
						expect(text, entry.id).not.toMatch(/\{\w+\}/);
					}
					expect(entry.text.length, entry.id).toBeLessThanOrEqual(600);
				}
			});
		});
	}

	it('has the same entries in every language', () => {
		const [first, ...others] = locales.map((locale) => buildIndex(locale).map((entry) => entry.id));
		for (const other of others) expect(other).toEqual(first);
	});
});

describe('the catalog and the pages', () => {
	it('has a list for every tab of the settings and for nothing else', () => {
		expect(Object.keys(catalog).sort()).toEqual(settingsTabs.map((tab) => tab.route).sort());
	});

	it('knows every form a page of the settings draws itself', () => {
		expect(pages.length).toBeGreaterThan(5);
		for (const [path, source] of pages) {
			const tab = `/settings/${path.split('/')[4]}`;
			for (const { name, sections } of shownSections(source)) {
				for (const section of sections) {
					expect(section.startsWith('?'), `${name} (${path}) is no SectionDef export`).toBe(false);
					expect(catalogSections(tab), `${name} on ${tab} is not in the catalog`).toContain(
						section
					);
				}
			}
		}
	});

	it('knows every form a component of a page draws', () => {
		const known = new Set(Object.keys(catalog).flatMap(catalogSections));
		for (const [path, source] of Object.entries(svelte)) {
			if (path.endsWith('/SectionForm.svelte')) continue;
			for (const { name, sections } of shownSections(source)) {
				for (const section of sections) {
					expect(known.has(section), `${name} (${path}) is not in the catalog`).toBe(true);
				}
			}
		}
	});

	it('does not name a form that no page shows', () => {
		const shown = new Set(
			Object.values(svelte).flatMap((source) =>
				shownSections(source).flatMap(({ sections }) => sections)
			)
		);
		for (const route of Object.keys(catalog)) {
			for (const section of catalogSections(route)) {
				expect(shown.has(section), `${section} is not drawn by any page`).toBe(true);
			}
		}
	});

	it('finds the anchor of every card on a page', () => {
		for (const parts of Object.values(catalog)) {
			for (const part of parts) {
				if (!('card' in part)) continue;
				// The cards of the services have one id per kind: `connection-<kind>`.
				const drawn = part.card.anchor.startsWith('connection-')
					? 'id={`connection-${info.kind}`}'
					: `id="${part.card.anchor}"`;
				expect(allSource.includes(drawn), `no page has ${drawn}`).toBe(true);
			}
		}
	});

	it('draws the anchors of forms and fields the way the index names them', () => {
		const form = svelte['/src/lib/settings/SectionForm.svelte'];
		expect(form.includes('`${def.section}-title`'), 'the id of a form card').toBe(true);
		expect(form.includes('`${def.section}-${field.name}`'), 'the id of a field').toBe(true);
	});
});
