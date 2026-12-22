import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { dictionaries } from './i18n/translate.ts';
import { defaultPalette, isPalette, PALETTE_COLOURS, palettes, type Palette } from './palettes.ts';
import { barColor } from './theme.svelte.ts';

const css = readFileSync(new URL('../routes/layout.css', import.meta.url), 'utf8');
const html = readFileSync(new URL('../app.html', import.meta.url), 'utf8');

/** The colour themes of routes/layout.css: every one but Graphit, which is the plain `:root`. */
const themed = palettes.filter((id) => id !== defaultPalette);

const TOKENS = [
	'surface',
	'surface-raised',
	'surface-sunken',
	'surface-hover',
	'border',
	'border-strong',
	'fg',
	'fg-muted',
	'fg-faint',
	'accent',
	'accent-fg',
	'accent-soft',
	'ok',
	'warn',
	'info',
	'danger'
];

/** The custom properties a rule of layout.css sets, found by its selector. */
function block(selector: string): Record<string, string> {
	const start = css.indexOf(`${selector} {`);
	if (start < 0) throw new Error(`layout.css has no rule ${selector}`);
	const body = css.slice(start + selector.length + 2, css.indexOf('}', start));
	return Object.fromEntries(
		[...body.matchAll(/--([\w-]+):\s*([^;]+);/g)].map((match) => [match[1], match[2].trim()])
	);
}

const light = (id: Palette) => block(`:root[data-palette='${id}']`);
const dark = (id: Palette) => block(`:root[data-palette='${id}'][data-theme='dark']`);
const device = (id: Palette) => block(`:root[data-palette='${id}']:not([data-theme='light'])`);

function luminance(hex: string): number {
	const channel = (at: number) => {
		const value = parseInt(hex.slice(at, at + 2), 16) / 255;
		return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
	};
	return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

/** WCAG 2.x contrast ratio of two colours, 1 to 21. */
function contrast(a: string, b: string): number {
	const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
	return (high + 0.05) / (low + 0.05);
}

const GROUNDS = ['surface', 'surface-raised', 'surface-sunken', 'surface-hover'];

/** The tokens of Graphit, the look every colour theme replaces: light, and dark on top of it. */
const graphit = { light: block(':root'), dark: block(":root[data-theme='dark']") };

describe('the list of colour themes', () => {
	it('starts with Graphit, the look the app always had', () => {
		expect(palettes[0]).toBe(defaultPalette);
		expect(defaultPalette).toBe('graphit');
		expect(new Set(palettes).size).toBe(palettes.length);
	});

	it('knows its themes and nothing else', () => {
		for (const id of palettes) expect(isPalette(id)).toBe(true);
		expect(isPalette('neon')).toBe(false);
		expect(isPalette(null)).toBe(false);
	});

	it('has a name and a sentence in both languages', () => {
		for (const id of palettes) {
			for (const locale of ['de', 'en'] as const) {
				const messages = dictionaries[locale] as Record<string, string>;
				expect(messages[`palette.${id}.name`], `${locale} ${id}`).toBeTruthy();
				expect(messages[`palette.${id}.text`], `${locale} ${id}`).toBeTruthy();
			}
		}
	});

	it('draws Graphit in its preview with the colours layout.css has', () => {
		for (const scheme of ['light', 'dark'] as const) {
			const tokens = graphit[scheme];
			expect(PALETTE_COLOURS.graphit[scheme]).toEqual({
				surface: tokens.surface,
				accent: tokens.accent,
				fg: tokens.fg
			});
		}
	});
});

describe.each(themed)('colour theme %s', (id) => {
	it('sets every colour of the frame in light and in dark', () => {
		expect(Object.keys(light(id))).toEqual(expect.arrayContaining(TOKENS));
		expect(Object.keys(dark(id)).sort()).toEqual([...TOKENS].sort());
	});

	it('is the same dark for the chosen dark mode and for the device', () => {
		expect(device(id)).toEqual(dark(id));
	});

	it('has the three colours of its preview and bar as layout.css has them', () => {
		for (const [scheme, tokens] of [
			['light', light(id)],
			['dark', dark(id)]
		] as const) {
			expect(PALETTE_COLOURS[id][scheme]).toEqual({
				surface: tokens.surface,
				accent: tokens.accent,
				fg: tokens.fg
			});
		}
	});

	it('has the grounds of the browser bar in the script of app.html', () => {
		const written = new RegExp(`${id}: \\['(#\\w{6})', '(#\\w{6})'\\]`).exec(html);
		expect(written?.slice(1)).toEqual([
			PALETTE_COLOURS[id].light.surface,
			PALETTE_COLOURS[id].dark.surface
		]);
	});

	it('is flat: only plain colours, no gradient and no blur', () => {
		const tokens = { ...light(id), ...dark(id) };
		for (const [name, value] of Object.entries(tokens)) {
			expect(value, name).toMatch(/^#[0-9a-f]{6}$/);
		}
	});

	it.each(['light', 'dark'] as const)('stays readable in %s', (scheme) => {
		const tokens = scheme === 'light' ? light(id) : dark(id);
		const on = (text: string, ground: string) => contrast(tokens[text], tokens[ground]);

		for (const ground of GROUNDS) {
			// Text: 7:1 (WCAG AAA), quiet text and the states 4.5:1 (AA) on every ground.
			expect(on('fg', ground), `fg on ${ground}`).toBeGreaterThanOrEqual(7);
			for (const quiet of ['fg-muted', 'fg-faint', 'ok', 'warn', 'info', 'danger']) {
				expect(on(quiet, ground), `${quiet} on ${ground}`).toBeGreaterThanOrEqual(4.5);
			}
		}
		// The accent: as a link on the grounds a page has, as a button's ground under its text,
		// and with the soft ground of an active entry under the text and as a text on it.
		for (const ground of GROUNDS.slice(0, 3)) {
			expect(on('accent', ground), `accent on ${ground}`).toBeGreaterThanOrEqual(4.5);
		}
		expect(on('accent-fg', 'accent'), 'accent-fg on accent').toBeGreaterThanOrEqual(4.5);
		expect(on('accent', 'accent-soft'), 'accent on accent-soft').toBeGreaterThanOrEqual(4.5);
		expect(on('fg', 'accent-soft'), 'fg on accent-soft').toBeGreaterThanOrEqual(7);
	});

	it.each(['light', 'dark'] as const)('keeps the lines of a chart visible in %s', (scheme) => {
		// The two chart colours are the same in every theme; a graphic needs 3:1 (WCAG 1.4.11) on the
		// page and on the cards that hold the chart.
		const tokens = scheme === 'light' ? light(id) : { ...light(id), ...dark(id) };
		for (const line of ['chart-1', 'chart-2']) {
			for (const ground of ['surface', 'surface-raised']) {
				expect(
					contrast(graphit[scheme][line], tokens[ground]),
					`${line} on ${ground}`
				).toBeGreaterThanOrEqual(3);
			}
		}
	});

	it('has a light variant that is light and a dark variant that is dark', () => {
		expect(luminance(light(id).surface)).toBeGreaterThan(0.5);
		expect(luminance(dark(id).surface)).toBeLessThan(0.05);
	});
});

describe('barColor', () => {
	const bright = '(prefers-color-scheme: light)';
	const night = '(prefers-color-scheme: dark)';

	it('takes the ground of the theme that applies', () => {
		expect(barColor('light', '', 'espresso')).toBe(PALETTE_COLOURS.espresso.light.surface);
		expect(barColor('dark', bright, 'espresso')).toBe(PALETTE_COLOURS.espresso.dark.surface);
	});

	it('follows the device with the scheme each tag stands for', () => {
		expect(barColor('system', night, 'wald')).toBe(PALETTE_COLOURS.wald.dark.surface);
		expect(barColor('system', bright, 'wald')).toBe(PALETTE_COLOURS.wald.light.surface);
	});

	it('is Graphit’s ground without a colour theme', () => {
		expect(barColor('light', '')).toBe(PALETTE_COLOURS.graphit.light.surface);
		expect(barColor('system', night, 'graphit')).toBe(PALETTE_COLOURS.graphit.dark.surface);
	});
});
