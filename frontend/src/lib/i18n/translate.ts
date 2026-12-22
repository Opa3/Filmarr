import type { MessageCatalog } from './catalog.ts';

export type MessageKey = keyof MessageCatalog;
export type Messages = Record<MessageKey, string>;
export type Params = Record<string, string | number>;

/** A message with what fills its placeholders, to hand to `t()` where it is shown. */
export interface Text {
	key: MessageKey;
	params?: Params;
}

export const locales = ['de', 'en'] as const;
export type Locale = (typeof locales)[number];

export const localeNames: Record<Locale, string> = { de: 'Deutsch', en: 'English' };

type MessageFile = { default: Record<string, string> };

/**
 * One file per area and language in ./messages (`<area>.de.ts`, `<area>.en.ts`), found by
 * themselves: a new area adds its two files and touches nothing here.
 */
const files: Record<Locale, Record<string, MessageFile>> = {
	de: import.meta.glob<MessageFile>('./messages/*.de.ts', { eager: true }),
	en: import.meta.glob<MessageFile>('./messages/*.en.ts', { eager: true })
};

/** `./messages/system.de.ts` → `system`. */
function areaOf(path: string): string {
	return path.slice(path.lastIndexOf('/') + 1).split('.')[0];
}

/** The messages of every area as its file defines them, per language. */
export const areas: Record<Locale, Record<string, Record<string, string>>> = {
	de: {},
	en: {}
};
for (const locale of locales) {
	for (const [path, file] of Object.entries(files[locale])) {
		areas[locale][areaOf(path)] = file.default;
	}
}

function merge(locale: Locale): Messages {
	return Object.assign({}, ...Object.values(areas[locale])) as Messages;
}

/** German is the reference: every key defined there must exist in all other languages. */
export const dictionaries: Record<Locale, Messages> = { de: merge('de'), en: merge('en') };

export function isLocale(value: unknown): value is Locale {
	return typeof value === 'string' && (locales as readonly string[]).includes(value);
}

/** Pick the UI language from a list of preferred languages (e.g. `navigator.languages`). */
export function detectLocale(preferred: readonly string[]): Locale {
	for (const tag of preferred) {
		const language = tag.toLowerCase().split('-')[0];
		if (isLocale(language)) return language;
	}
	return 'en';
}

/** Whether a key built at runtime (e.g. from an API code) has a message. */
export function hasMessage(key: string): key is MessageKey {
	return key in dictionaries.de;
}

export function translate(locale: Locale, key: MessageKey, params: Params = {}): string {
	const template: string = dictionaries[locale][key] ?? dictionaries.de[key] ?? key;
	return template.replace(/\{(\w+)\}/g, (placeholder, name: string) =>
		name in params ? String(params[name]) : placeholder
	);
}
