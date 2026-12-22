/**
 * The words of the page "Untertitel": languages as people say them, and what a failed order
 * means.
 */
import type { Searched, SubtitleFailure } from '#lib/api/subtitles.ts';
import type { Locale, Text } from '#lib/i18n/translate.ts';

/** Bazarr's own two-letter codes that are not ISO 639-1. */
const bazarrCodes: Record<string, string> = { pb: 'pt-BR', zt: 'zh-Hant', ze: 'zh' };

export interface LanguageWords {
	/** `Deutsch`, `Englisch`. */
	name: string;
	variant: 'forced' | 'hi' | null;
}

/** `en:forced` → the name of the language and its variant. */
export function languageWords(label: string, locale: Locale): LanguageWords {
	const [code, variant] = label.split(':');
	let name = code;
	try {
		name =
			new Intl.DisplayNames([locale], { type: 'language' }).of(bazarrCodes[code] ?? code) ?? code;
	} catch {
		// A code Intl does not know as a language: show it as it is.
	}
	return {
		name,
		variant: variant === 'forced' ? 'forced' : variant === 'hi' ? 'hi' : null
	};
}

/** `en:forced` → `Englisch (erzwungen)`. */
export function languageText(
	label: string,
	locale: Locale,
	variants: Record<'forced' | 'hi', string>
): string {
	const words = languageWords(label, locale);
	return words.variant ? `${words.name} (${variants[words.variant]})` : words.name;
}

/** What went wrong with an order, in the words of the page. */
export function subtitleFailureText(failure: SubtitleFailure): Text {
	switch (failure.code) {
		case null:
			return { key: 'subtitles.failure.other' };
		case 'refused':
			return failure.reason
				? { key: 'subtitles.failure.refused', params: { reason: failure.reason } }
				: { key: 'subtitles.failure.other' };
		default:
			return { key: `subtitles.failure.${failure.code}` };
	}
}

/** `S01E03`. */
export function episodeCode(season: number, episode: number): string {
	return `S${String(season).padStart(2, '0')}E${String(episode).padStart(2, '0')}`;
}

/** Hits that fit well (score from 0 to 1) as a whole percentage. */
export function scorePercent(score: number): number {
	return Math.round(Math.min(Math.max(score, 0), 1) * 100);
}

/** What the page says after Bazarr was asked to search. */
export function searchedTexts(searched: Pick<Searched, 'episodes' | 'left_out'>): Text[] {
	const texts: Text[] = [
		searched.episodes.length > 1
			? { key: 'subtitles.searched.episodes', params: { count: searched.episodes.length } }
			: { key: 'subtitles.searched' }
	];
	if (searched.left_out > 0) {
		texts.push({ key: 'subtitles.searched.leftOut', params: { count: searched.left_out } });
	}
	return texts;
}
