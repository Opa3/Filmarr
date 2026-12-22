import { describe, expect, it } from 'vitest';
import { barColor, isTheme, themeFor, themes } from './theme.svelte.ts';

describe('themeFor', () => {
	it('follows the device for someone who never chose', () => {
		expect(themeFor(null)).toBe('system');
	});

	it('keeps a choice, the device included', () => {
		for (const choice of themes) expect(themeFor(choice)).toBe(choice);
	});

	it('ignores what it does not know', () => {
		expect(themeFor('sepia')).toBe('system');
		expect(themeFor('')).toBe('system');
		expect(isTheme(undefined)).toBe(false);
	});
});

describe('barColor', () => {
	const light = '(prefers-color-scheme: light)';
	const dark = '(prefers-color-scheme: dark)';

	it('gives every tag the colour of a chosen theme', () => {
		expect(barColor('dark', light)).toBe('#141516');
		expect(barColor('dark', dark)).toBe('#141516');
		expect(barColor('light', dark)).toBe('#f5f4ef');
	});

	it('leaves each tag the colour of its own scheme with the device’s choice', () => {
		expect(barColor('system', light)).toBe('#f5f4ef');
		expect(barColor('system', dark)).toBe('#141516');
	});
});
