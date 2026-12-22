import type { QualitySettings } from '#lib/api/quality.ts';
import { fieldErrors, getSection, updateSection, type SectionChanges } from '#lib/api/settings.ts';
import { t } from '#lib/i18n/index.svelte.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import type { FieldDef, SectionDef } from '#lib/settings/form.ts';

/**
 * Section "quality": the rules for resolution, size and languages (settings page "Qualität").
 * The limits are the backend's (core/settings/sections/quality.py).
 *
 * The form knows text, numbers and switches, not lists, and a select holds text. So the two
 * lists of languages are spread over four selects each (`audio_language_1` …), and the
 * resolutions travel as text; `toForm` and `fromForm` convert between the API's shape and the
 * form's.
 */

/** The languages the backend knows (core/quality/languages.py). */
export const languageCodes = [
	'de',
	'en',
	'fr',
	'es',
	'it',
	'nl',
	'pt',
	'ru',
	'pl',
	'tr',
	'ja',
	'ko',
	'zh',
	'sv',
	'da',
	'fi'
] as const;

export const resolutions = [480, 720, 1080, 2160] as const;

/** How many languages a list takes (the backend's limit). */
export const SLOTS = 4;

const lists = {
	audio_languages: 'audio_language_',
	subtitle_languages: 'subtitle_language_'
} as const;
type ListName = keyof typeof lists;
const listNames = Object.keys(lists) as ListName[];

/** The section as the form holds it: every value of the API but the lists, plus the slots. */
export type FormValues = Record<string, unknown>;

export function slotName(list: ListName, index: number): string {
	return `${lists[list]}${index + 1}`;
}

function slotNames(list: ListName): string[] {
	return Array.from({ length: SLOTS }, (_, index) => slotName(list, index));
}

export function toForm(settings: QualitySettings): FormValues {
	const { audio_languages, subtitle_languages, min_resolution, max_resolution, ...rest } = settings;
	const form: FormValues = {
		...rest,
		min_resolution: String(min_resolution),
		max_resolution: String(max_resolution)
	};
	const values = { audio_languages, subtitle_languages };
	for (const list of listNames) {
		slotNames(list).forEach((name, index) => (form[name] = values[list][index] ?? ''));
	}
	return form;
}

/**
 * The changes of the form as the API takes them. A list is sent whole as soon as one of its
 * slots changed: the slots the form did not change come from `current`, the values as the form
 * was loaded or saved the last time. Empty slots drop out, so a gap closes.
 */
export function fromForm(changes: SectionChanges, current: FormValues): SectionChanges {
	const sent: SectionChanges = {};
	const slots = new Set(listNames.flatMap(slotNames));
	for (const [name, value] of Object.entries(changes)) {
		if (slots.has(name)) continue;
		sent[name] = name === 'min_resolution' || name === 'max_resolution' ? Number(value) : value;
	}
	for (const list of listNames) {
		const names = slotNames(list);
		if (!names.some((name) => name in changes)) continue;
		sent[list] = names
			.map((name) => String(name in changes ? changes[name] : (current[name] ?? '')))
			.filter((code) => code !== '');
	}
	return sent;
}

/**
 * The field errors of the API for the form's fields: an error of a list goes to its first
 * slot, one that belongs to no field (the minimum above the maximum; the backend names it `?`)
 * to the maximum.
 */
export function errorsToForm(errors: Record<string, string>): Record<string, string> {
	const mapped: Record<string, string> = {};
	for (const [key, message] of Object.entries(errors)) {
		const list = listNames.find((name) => key === name || key.startsWith(`${name}.`));
		const field = list ? slotName(list, 0) : key === '' || key === '?' ? 'max_resolution' : key;
		if (!(field in mapped)) mapped[field] = message;
	}
	return mapped;
}

/** The English messages of the backend that a person can run into, in the language of the page. */
const sayings: readonly (readonly [RegExp, MessageKey])[] = [
	[/listed twice/, 'quality.error.duplicate'],
	[/must not be above/, 'quality.error.range']
];

export function localized(message: string): string {
	const known = sayings.find(([pattern]) => pattern.test(message));
	return known ? t(known[1]) : message;
}

let loaded: FormValues = {};

function remember(settings: QualitySettings): FormValues {
	loaded = toForm(settings);
	return loaded;
}

const resolutionOptions: FieldDef['options'] = resolutions.map((lines) => ({
	value: String(lines),
	label: `quality.resolution.${lines}` as MessageKey
}));

const languageOptions = (none: MessageKey): NonNullable<FieldDef['options']> => [
	{ value: '', label: none },
	...languageCodes.map((code) => ({
		value: code,
		label: `quality.language.${code}` as MessageKey
	}))
];

const ordinals = ['first', 'second', 'third', 'fourth'] as const;

function audioSlots(): FieldDef[] {
	return ordinals.map((ordinal, index) => ({
		name: slotName('audio_languages', index),
		kind: 'select',
		label: `quality.settings.audio.${ordinal}` as MessageKey,
		help: index < 2 ? (`quality.settings.audio.${ordinal}.hint` as MessageKey) : undefined,
		options: languageOptions('quality.language.none')
	}));
}

function subtitleSlots(): FieldDef[] {
	return ordinals.map((ordinal, index) => ({
		name: slotName('subtitle_languages', index),
		kind: 'select',
		label: `quality.settings.subtitles.${ordinal}` as MessageKey,
		help: index === 0 ? 'quality.settings.subtitles.first.hint' : undefined,
		options: languageOptions('quality.language.none')
	}));
}

export const qualitySettings: SectionDef = {
	section: 'quality',
	title: 'quality.settings.title',
	description: 'quality.settings.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'quality.settings.enabled',
			help: 'quality.settings.enabled.hint'
		},
		{ name: 'heading_resolution', kind: 'heading', label: 'quality.settings.resolution' },
		{
			name: 'min_resolution',
			kind: 'select',
			label: 'quality.settings.minResolution',
			help: 'quality.settings.minResolution.hint',
			options: resolutionOptions
		},
		{
			name: 'max_resolution',
			kind: 'select',
			label: 'quality.settings.maxResolution',
			help: 'quality.settings.maxResolution.hint',
			options: resolutionOptions
		},
		{
			name: 'upgrades',
			kind: 'toggle',
			label: 'quality.settings.upgrades',
			help: 'quality.settings.upgrades.hint'
		},
		{ name: 'heading_size', kind: 'heading', label: 'quality.settings.size' },
		{
			name: 'max_movie_gb',
			kind: 'number',
			label: 'quality.settings.maxMovie',
			help: 'quality.settings.maxMovie.hint',
			min: 0,
			max: 10000,
			step: 0.5
		},
		{
			name: 'max_episode_gb',
			kind: 'number',
			label: 'quality.settings.maxEpisode',
			help: 'quality.settings.maxEpisode.hint',
			min: 0,
			max: 10000,
			step: 0.5
		},
		{
			name: 'max_season_gb',
			kind: 'number',
			label: 'quality.settings.maxSeason',
			help: 'quality.settings.maxSeason.hint',
			min: 0,
			max: 10000,
			step: 0.5
		},
		{ name: 'heading_audio', kind: 'heading', label: 'quality.settings.audio' },
		...audioSlots(),
		{
			name: 'audio_original',
			kind: 'toggle',
			label: 'quality.settings.audioOriginal',
			help: 'quality.settings.audioOriginal.hint'
		},
		{
			name: 'audio_required',
			kind: 'toggle',
			label: 'quality.settings.audioRequired',
			help: 'quality.settings.audioRequired.hint'
		},
		{ name: 'heading_subtitles', kind: 'heading', label: 'quality.settings.subtitles' },
		...subtitleSlots(),
		{
			name: 'subtitle_skip_if_audio',
			kind: 'toggle',
			label: 'quality.settings.subtitleSkip',
			help: 'quality.settings.subtitleSkip.hint'
		}
	],
	load: async () => remember(await getSection<QualitySettings>('quality')),
	save: async (changes) =>
		remember(await updateSection<QualitySettings>('quality', fromForm(changes, loaded))),
	errorsOf: (error) =>
		Object.fromEntries(
			Object.entries(errorsToForm(fieldErrors(error))).map(([field, message]) => [
				field,
				localized(message)
			])
		)
};
