import {
	defaultPalette,
	isPalette,
	PALETTE_COLOURS,
	type Palette,
	type Scheme
} from '#lib/palettes.ts';
import { readStored, writeStored } from '#lib/storage.ts';

export const themes = ['system', 'light', 'dark'] as const;
export type Theme = (typeof themes)[number];

// The same keys and the same rules are in the inline script of app.html, before the first paint.
const STORAGE_KEY = 'filmarr.theme';
const PALETTE_KEY = 'filmarr.palette';

/** The colour of the browser's bar per theme: the ground (`--surface`) of layout.css. */
const BAR: Record<Scheme, string> = { light: '#f5f4ef', dark: '#141516' };

export function isTheme(value: unknown): value is Theme {
	return typeof value === 'string' && (themes as readonly string[]).includes(value);
}

/** What applies: the stored choice. Someone who never chose gets what the device says. */
export function themeFor(stored: string | null): Theme {
	return isTheme(stored) ? stored : 'system';
}

/**
 * The colour of the browser's bar for a `theme-color` tag: the ground of the theme that applies
 * (light, dark and the colour theme, `palettes.ts`), or with the device's choice the one of the
 * scheme the tag stands for (its `media`).
 */
export function barColor(value: Theme, media: string, colours: Palette = defaultPalette): string {
	const scheme: Scheme = value === 'system' ? (media.includes('dark') ? 'dark' : 'light') : value;
	return colours === defaultPalette ? BAR[scheme] : PALETTE_COLOURS[colours][scheme].surface;
}

const stored = readStored(STORAGE_KEY);
let saved = $state<Theme | null>(isTheme(stored) ? stored : null);
const storedPalette = readStored(PALETTE_KEY);
let savedPalette = $state<Palette | null>(isPalette(storedPalette) ? storedPalette : null);

function apply(): void {
	if (typeof document === 'undefined') return;
	const root = document.documentElement;
	const value = themeFor(saved);
	const colours = savedPalette ?? defaultPalette;
	if (value === 'system') delete root.dataset.theme;
	else root.dataset.theme = value;
	if (colours === defaultPalette) delete root.dataset.palette;
	else root.dataset.palette = colours;
	for (const meta of document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) {
		meta.content = barColor(value, meta.media, colours);
	}
}

/** Light, dark or as the device says. Kept in this browser. */
export const theme = {
	get current(): Theme {
		return themeFor(saved);
	},
	set current(value: Theme) {
		saved = value;
		writeStored(STORAGE_KEY, value);
		apply();
	},
	/** What was chosen, `null`: nothing yet (the device decides). */
	get chosen(): Theme | null {
		return saved;
	}
};

/**
 * The colour theme (`palettes.ts`), chosen apart from light or dark and kept the same way: in
 * this browser.
 */
export const palette = {
	/** The colour theme that applies: the choice, else Graphit. */
	get current(): Palette {
		return savedPalette ?? defaultPalette;
	},
	set current(value: Palette) {
		savedPalette = value;
		writeStored(PALETTE_KEY, value);
		apply();
	},
	/** What was chosen, `null`: nothing yet (Graphit applies). */
	get chosen(): Palette | null {
		return savedPalette;
	}
};
