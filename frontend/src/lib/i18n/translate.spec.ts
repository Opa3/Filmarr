import { describe, expect, it } from 'vitest';
import { areas, detectLocale, dictionaries, isLocale, locales, translate } from './translate.ts';

describe('translate', () => {
	it('returns the message in the requested language', () => {
		expect(translate('de', 'error.network')).toBe('Filmarr ist nicht erreichbar.');
		expect(translate('en', 'error.network')).toBe('Filmarr cannot be reached.');
	});

	it('fills in parameters', () => {
		expect(translate('en', 'error.http', { status: 503 })).toBe('The request failed (HTTP 503).');
	});

	it('keeps placeholders without a value visible', () => {
		expect(translate('de', 'error.http')).toBe('Die Anfrage ist fehlgeschlagen (HTTP {status}).');
	});
});

describe('message files', () => {
	it('are found by themselves, one per area and language', () => {
		expect(Object.keys(areas.de)).toContain('common');
		expect(Object.keys(areas.en).sort()).toEqual(Object.keys(areas.de).sort());
	});

	it('define the same keys in every language, area by area', () => {
		for (const area of Object.keys(areas.de)) {
			expect(Object.keys(areas.en[area] ?? {}).sort(), area).toEqual(
				Object.keys(areas.de[area]).sort()
			);
		}
	});

	it('never define a key twice', () => {
		// Two areas with the same key would silently overwrite each other when merged.
		for (const locale of locales) {
			const owner = new Map<string, string>();
			for (const [area, messages] of Object.entries(areas[locale])) {
				for (const key of Object.keys(messages)) {
					expect(owner.get(key), `${key} (${locale}) in ${area}`).toBeUndefined();
					owner.set(key, area);
				}
			}
		}
	});

	it('use the same placeholders in every language', () => {
		const placeholders = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort();
		for (const key of Object.keys(dictionaries.de) as (keyof typeof dictionaries.de)[]) {
			expect(placeholders(dictionaries.en[key]), key).toEqual(placeholders(dictionaries.de[key]));
		}
	});
});

describe('detectLocale', () => {
	it('uses the first supported language', () => {
		expect(detectLocale(['fr-FR', 'de-AT', 'en'])).toBe('de');
	});

	it('falls back to English', () => {
		expect(detectLocale(['fr', 'es'])).toBe('en');
		expect(detectLocale([])).toBe('en');
	});
});

describe('isLocale', () => {
	it('accepts only supported languages', () => {
		expect(isLocale('de')).toBe(true);
		expect(isLocale('fr')).toBe(false);
		expect(isLocale(null)).toBe(false);
	});
});
