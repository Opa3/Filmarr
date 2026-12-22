import { dictionaries, hasMessage } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import { appName, itemLink, kindLabel, kindTone, knownKinds } from './kinds.ts';

describe('knownKinds', () => {
	it('have a short word in German and in English', () => {
		for (const kind of knownKinds) {
			const key = `dashboard.kind.${kind}`;
			expect(hasMessage(key), kind).toBe(true);
			expect(dictionaries.de[key as keyof typeof dictionaries.de], kind).toBeTruthy();
			expect(dictionaries.en[key as keyof typeof dictionaries.en], kind).toBeTruthy();
		}
	});

	it('are all the kinds Filmarr sends: its interventions and the states of what loads', () => {
		for (const kind of [
			'approval',
			'import_blocked',
			'download_failed',
			'stalled',
			'not_found',
			'request_failed',
			'not_in_jellyfin',
			'subtitles_missing',
			'service',
			'downloading',
			'importing'
		]) {
			expect(knownKinds, kind).toContain(kind);
		}
	});
});

describe('kindLabel', () => {
	it('words a known kind', () => {
		expect(kindLabel('import_blocked').length).toBeGreaterThan(0);
		expect(kindLabel('import_blocked')).not.toBe('import_blocked');
	});

	it('shows a kind of a newer version of the other app as it is', () => {
		expect(kindLabel('quarantined')).toBe('quarantined');
	});
});

describe('kindTone', () => {
	it('shows what went wrong in red and what waits on a person in amber', () => {
		expect(kindTone('stuck', 'download_failed')).toBe('danger');
		expect(kindTone('stuck', 'failed')).toBe('danger');
		expect(kindTone('stuck', 'approval')).toBe('warn');
		expect(kindTone('stuck', 'something_new')).toBe('warn');
	});

	it('shows what loads as busy and what is new as fine, whatever the kind', () => {
		expect(kindTone('loading', 'downloading')).toBe('busy');
		expect(kindTone('recent', 'available')).toBe('ok');
	});
});

describe('itemLink', () => {
	it('puts the folder the app is served from before a path of the app', () => {
		expect(itemLink({ href: '/titles/4', external: false }, '')).toBe('/titles/4');
		expect(itemLink({ href: '/titles/4', external: false }, '/filmarr')).toBe('/filmarr/titles/4');
	});

	it('leaves the address in the other app as it is', () => {
		expect(
			itemLink({ href: 'https://books.example/app/books/B01', external: true }, '/filmarr')
		).toBe('https://books.example/app/books/B01');
	});
});

describe('appName', () => {
	it('names the apps as they write themselves', () => {
		expect(appName('audioarr')).toBe('AudioARR');
		expect(appName('filmarr')).toBe('Filmarr');
	});
});
