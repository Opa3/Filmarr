import { readStored, writeStored } from '#lib/storage.ts';
import {
	detectLocale,
	isLocale,
	translate,
	type Locale,
	type MessageKey,
	type Params
} from './translate.ts';

export {
	hasMessage,
	localeNames,
	locales,
	type Locale,
	type MessageKey,
	type Text
} from './translate.ts';

const STORAGE_KEY = 'filmarr.locale';

function initialLocale(): Locale {
	const stored = readStored(STORAGE_KEY);
	if (isLocale(stored)) return stored;
	return detectLocale(typeof navigator === 'undefined' ? [] : navigator.languages);
}

let current = $state<Locale>(initialLocale());

export const i18n = {
	get locale(): Locale {
		return current;
	},
	set locale(value: Locale) {
		current = value;
		writeStored(STORAGE_KEY, value);
	},
	/** What was chosen, `null`: nothing yet (the browser's language applies). */
	get chosen(): Locale | null {
		const stored = readStored(STORAGE_KEY);
		return isLocale(stored) ? stored : null;
	}
};

/** Translate a message. Reactive: templates update when the language changes. */
export function t(key: MessageKey, params?: Params): string {
	return translate(current, key, params);
}
