import type { QualitySettings } from '#lib/api/quality.ts';
import { dictionaries } from '#lib/i18n/translate.ts';
import {
	asSaved,
	changesFrom,
	initialState,
	isTextKind,
	type FieldDef
} from '#lib/settings/form.ts';
import { describe, expect, it } from 'vitest';
import {
	errorsToForm,
	fromForm,
	languageCodes,
	localized,
	qualitySettings,
	resolutions,
	slotName,
	toForm
} from './settings.ts';

const defaults: QualitySettings = {
	enabled: false,
	min_resolution: 720,
	max_resolution: 1080,
	upgrades: true,
	max_movie_gb: 15,
	max_episode_gb: 4,
	max_season_gb: 50,
	audio_languages: ['de', 'en'],
	audio_original: true,
	audio_required: true,
	subtitle_languages: ['de', 'en'],
	subtitle_skip_if_audio: true
};

describe('toForm', () => {
	it('spreads the lists over four slots and turns the resolutions into text', () => {
		const form = toForm(defaults);

		expect(form).toMatchObject({
			enabled: false,
			min_resolution: '720',
			max_resolution: '1080',
			max_movie_gb: 15,
			audio_language_1: 'de',
			audio_language_2: 'en',
			audio_language_3: '',
			audio_language_4: '',
			subtitle_language_1: 'de',
			subtitle_language_2: 'en',
			subtitle_language_3: '',
			subtitle_language_4: ''
		});
		expect(form).not.toHaveProperty('audio_languages');
		expect(form).not.toHaveProperty('subtitle_languages');
	});

	it('leaves a list that is empty empty', () => {
		const form = toForm({ ...defaults, subtitle_languages: [] });

		expect([1, 2, 3, 4].map((n) => form[`subtitle_language_${n}`])).toEqual(['', '', '', '']);
	});
});

describe('fromForm', () => {
	const current = toForm(defaults);

	it('sends nothing for nothing', () => {
		expect(fromForm({}, current)).toEqual({});
	});

	it('sends the plain fields as they are and the resolutions as numbers', () => {
		expect(
			fromForm({ enabled: true, max_movie_gb: 12.5, max_resolution: '2160' }, current)
		).toEqual({ enabled: true, max_movie_gb: 12.5, max_resolution: 2160 });
	});

	it('sends a list whole when one slot changed, the others as they were', () => {
		expect(fromForm({ audio_language_2: 'fr' }, current)).toEqual({
			audio_languages: ['de', 'fr']
		});
		expect(fromForm({ audio_language_3: 'es' }, current)).toEqual({
			audio_languages: ['de', 'en', 'es']
		});
	});

	it('closes a gap and keeps the order of the slots', () => {
		expect(fromForm({ audio_language_1: '' }, current)).toEqual({ audio_languages: ['en'] });
		expect(fromForm({ audio_language_1: 'en', audio_language_2: 'de' }, current)).toEqual({
			audio_languages: ['en', 'de']
		});
	});

	it('can empty a list', () => {
		expect(fromForm({ subtitle_language_1: '', subtitle_language_2: '' }, current)).toEqual({
			subtitle_languages: []
		});
	});

	it('keeps the two lists apart', () => {
		expect(fromForm({ subtitle_language_1: 'fr', audio_language_4: 'it' }, current)).toEqual({
			subtitle_languages: ['fr', 'en'],
			audio_languages: ['de', 'en', 'it']
		});
	});
});

describe('errorsToForm', () => {
	it('puts the error of a list on its first slot', () => {
		expect(errorsToForm({ audio_languages: 'a language is listed twice' })).toEqual({
			audio_language_1: 'a language is listed twice'
		});
		expect(errorsToForm({ 'subtitle_languages.1': 'unknown language: xx' })).toEqual({
			subtitle_language_1: 'unknown language: xx'
		});
	});

	it('puts an error that belongs to no field on the maximum, and keeps the others', () => {
		for (const key of ['', '?']) {
			expect(
				errorsToForm({
					[key]: 'min_resolution must not be above max_resolution',
					max_movie_gb: 'x'
				})
			).toEqual({
				max_resolution: 'min_resolution must not be above max_resolution',
				max_movie_gb: 'x'
			});
		}
	});
});

describe('localized', () => {
	it('says the two refusals a person can run into in the language of the page', () => {
		expect(localized('a language is listed twice')).toBe(
			dictionaries.en['quality.error.duplicate']
		);
		expect(localized('min_resolution must not be above max_resolution')).toBe(
			dictionaries.en['quality.error.range']
		);
	});

	it('leaves every other message as the backend worded it', () => {
		expect(localized('unknown language: xx')).toBe('unknown language: xx');
		expect(localized('Input should be less than or equal to 10000')).toBe(
			'Input should be less than or equal to 10000'
		);
	});
});

describe('the section as a form', () => {
	const fields = qualitySettings.fields;

	it('shows every field of the backend, and the slots for the lists', () => {
		const names = fields.filter((field) => field.kind !== 'heading').map((field) => field.name);

		expect(names).toEqual([
			'enabled',
			'min_resolution',
			'max_resolution',
			'upgrades',
			'max_movie_gb',
			'max_episode_gb',
			'max_season_gb',
			...[1, 2, 3, 4].map((n) => `audio_language_${n}`),
			'audio_original',
			'audio_required',
			...[1, 2, 3, 4].map((n) => `subtitle_language_${n}`),
			'subtitle_skip_if_audio'
		]);
		expect(names).toContain(slotName('audio_languages', 3));
	});

	it('is saved as it was loaded: nothing changed, nothing to send', () => {
		const saved = asSaved(toForm(defaults));

		const state = initialState(saved, fields);

		expect(changesFrom(saved, state, fields)).toEqual({});
		expect(state.text.min_resolution).toBe('720');
		expect(state.text.audio_language_2).toBe('en');
		expect(state.flags.audio_required).toBe(true);
		expect(state.numbers.max_season_gb).toBe(50);
	});

	it('offers a select only values the backend accepts', () => {
		const offered = (name: string): string[] =>
			(fields.find((field) => field.name === name)?.options ?? []).map((option) => option.value);

		expect(offered('min_resolution')).toEqual(resolutions.map(String));
		expect(offered('audio_language_1')).toEqual(['', ...languageCodes]);
		expect(new Set(languageCodes).size).toBe(languageCodes.length);
	});

	it('has a German and an English text for everything it shows', () => {
		const keys = new Set<string>([qualitySettings.title, qualitySettings.description ?? '']);
		for (const field of fields as readonly FieldDef[]) {
			if (field.label) keys.add(field.label);
			if (field.help) keys.add(field.help);
			for (const option of field.options ?? []) keys.add(option.label);
		}

		for (const key of keys) {
			expect(dictionaries.de[key as keyof typeof dictionaries.de], key).toBeTruthy();
			expect(dictionaries.en[key as keyof typeof dictionaries.en], key).toBeTruthy();
		}
	});

	it('keeps text fields apart from the numbers it sends as numbers', () => {
		const kinds = Object.fromEntries(fields.map((field) => [field.name, field.kind]));

		expect(isTextKind(kinds.min_resolution)).toBe(true);
		expect(kinds.max_movie_gb).toBe('number');
	});
});
