/**
 * How a cleanup suggestion is put in words: why it is suggested, and by which rules (FP-21.1,
 * docs/aufraeumen.md).
 */
import type { CleanupChecked, CleanupRules, Suggestion } from '#lib/api/cleanup.ts';
import type { CleanupFilters } from './filters.ts';
import { formatBytes, formatRelative } from '#lib/format.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

export interface Sentence {
	key: MessageKey;
	params: Record<string, string | number>;
}

/** The reason in one sentence: never watched, watched long ago, or big and not watched. */
export function reason(item: Suggestion, locale: string, now: Date = new Date()): Sentence {
	const size = item.size_bytes === null ? '' : formatBytes(item.size_bytes, locale);
	const added = item.added_at === null ? '' : formatRelative(item.added_at, locale, now);
	const when =
		item.last_watched_at === null ? '' : formatRelative(item.last_watched_at, locale, now);
	const name = item.last_watched_by ?? '';

	if (!item.watched) {
		if (item.rule === 'large') {
			return { key: 'cleanup.reason.largeNever', params: { size, added } };
		}
		return { key: 'cleanup.reason.never', params: { added } };
	}
	const large = item.rule === 'large';
	if (item.last_watched_at === null) {
		return large
			? { key: 'cleanup.reason.largeUnknown', params: { size } }
			: { key: 'cleanup.reason.longAgoUnknown', params: {} };
	}
	if (large) {
		return name
			? { key: 'cleanup.reason.largeBy', params: { size, when, name } }
			: { key: 'cleanup.reason.large', params: { size, when } };
	}
	return name
		? { key: 'cleanup.reason.longAgoBy', params: { when, name } }
		: { key: 'cleanup.reason.longAgo', params: { when } };
}

export interface Nothing {
	title: MessageKey;
	sentences: Sentence[];
}

/** Why there is no suggestion: what was checked, and why none of it meets a rule. */
export function nothing(
	checked: CleanupChecked,
	rules: CleanupRules,
	kind: CleanupFilters['kind']
): Nothing {
	const title = kind === 'all' ? 'cleanup.empty.title' : (`cleanup.empty.${kind}` as const);
	if (checked.titles === 0) {
		return { title, sentences: [{ key: 'cleanup.empty.noFiles', params: {} }] };
	}
	return {
		title,
		sentences: [
			{
				key: 'cleanup.empty.checked',
				params: {
					titles: checked.titles,
					watched: rules.watched_months,
					lately: checked.watched_lately,
					never: rules.never_months,
					fresh: checked.too_new
				}
			},
			{ key: 'cleanup.empty.hint', params: {} }
		]
	};
}

/** The rules the suggestions were made with, in one sentence. */
export function rulesSentence(rules: CleanupRules, locale: string): Sentence {
	return {
		key: rules.seasons ? 'cleanup.rules' : 'cleanup.rules.noSeasons',
		params: {
			watched: rules.watched_months,
			never: rules.never_months,
			size: formatBytes(rules.large_bytes, locale),
			large: rules.large_months
		}
	};
}
