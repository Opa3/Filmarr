import { ApiError } from '#lib/api/client.ts';
import { gapSearch, subtitleFailureOf } from '#lib/api/subtitles.ts';
import { describe, expect, it } from 'vitest';
import {
	episodeCode,
	languageText,
	languageWords,
	scorePercent,
	searchedTexts,
	subtitleFailureText
} from './words.ts';

const variants = { forced: 'erzwungen', hi: 'für Hörgeschädigte' };

describe('languageWords', () => {
	it('names the language in the language of the page', () => {
		expect(languageWords('de', 'de')).toEqual({ name: 'Deutsch', variant: null });
		expect(languageWords('de', 'en')).toEqual({ name: 'German', variant: null });
		expect(languageWords('en:forced', 'de')).toEqual({ name: 'Englisch', variant: 'forced' });
		expect(languageWords('en:hi', 'de').variant).toBe('hi');
	});

	it("knows Bazarr's own codes and leaves unknown ones as they are", () => {
		expect(languageWords('pb', 'en').name).toContain('Portuguese');
		expect(languageWords('x1', 'de').name).toBe('x1');
	});

	it('puts the variant in brackets', () => {
		expect(languageText('en:forced', 'de', variants)).toBe('Englisch (erzwungen)');
		expect(languageText('de', 'de', variants)).toBe('Deutsch');
	});
});

describe('subtitleFailureText', () => {
	it("says Bazarr's own words where it refused", () => {
		const error = new ApiError(409, {
			detail: { code: 'refused', message: 'x', reason: 'All providers are throttled' }
		});

		expect(subtitleFailureText(subtitleFailureOf(error))).toEqual({
			key: 'subtitles.failure.refused',
			params: { reason: 'All providers are throttled' }
		});
	});

	it('has a text of its own for each code, and one for the rest', () => {
		const gone = new ApiError(409, { detail: { code: 'gone', message: 'x' } });

		expect(subtitleFailureText(subtitleFailureOf(gone)).key).toBe('subtitles.failure.gone');
		expect(subtitleFailureText(subtitleFailureOf(new ApiError(null))).key).toBe(
			'subtitles.failure.other'
		);
		expect(subtitleFailureText(subtitleFailureOf(new Error('x'))).key).toBe(
			'subtitles.failure.other'
		);
	});
});

describe('the small things', () => {
	it('writes episodes and scores', () => {
		expect(episodeCode(1, 3)).toBe('S01E03');
		expect(episodeCode(12, 104)).toBe('S12E104');
		expect(scorePercent(0.934)).toBe(93);
		expect(scorePercent(1.2)).toBe(100);
	});

	it('leaves the defaults out of the address', () => {
		expect(gapSearch({})).toBe('');
		expect(gapSearch({ sort: 'since', q: '  ' })).toBe('');
		expect(gapSearch({ kind: 'series', language: 'en:forced', sort: 'name', limit: 50 })).toBe(
			'?kind=series&language=en%3Aforced&sort=name&limit=50'
		);
	});
});

describe('searchedTexts', () => {
	it('says Bazarr searches, and for how many episodes when there are several', () => {
		expect(searchedTexts({ episodes: [], left_out: 0 })).toEqual([{ key: 'subtitles.searched' }]);
		expect(searchedTexts({ episodes: [{ season: 1, episode: 3 }], left_out: 0 })).toEqual([
			{ key: 'subtitles.searched' }
		]);
		expect(
			searchedTexts({
				episodes: [
					{ season: 1, episode: 1 },
					{ season: 1, episode: 2 }
				],
				left_out: 0
			})
		).toEqual([{ key: 'subtitles.searched.episodes', params: { count: 2 } }]);
	});

	it('names the episodes left for the next search', () => {
		const texts = searchedTexts({ episodes: [{ season: 1, episode: 1 }], left_out: 7 });

		expect(texts[1]).toEqual({ key: 'subtitles.searched.leftOut', params: { count: 7 } });
	});
});
