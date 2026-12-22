import type { ReleaseHit } from '#lib/api/interventions.ts';
import { describe, expect, it } from 'vitest';
import { ageText, hitMeta, sortHits } from './releases.ts';

function hit(overrides: Partial<ReleaseHit> = {}): ReleaseHit {
	return {
		id: 'a',
		title: 'Aftersun.2022.1080p.WEB',
		indexer: 'Usenet One',
		protocol: 'usenet',
		size_bytes: 4_000_000_000,
		age_hours: 30,
		seeders: null,
		leechers: null,
		quality: 'WEBDL-1080p',
		languages: ['German'],
		custom_formats: [],
		custom_format_score: 0,
		approved: true,
		rejections: [],
		download_allowed: true,
		season_number: null,
		episode_numbers: [],
		full_season: false,
		...overrides
	};
}

describe('sortHits', () => {
	it('puts what the service would take first, then rejected ones, then what cannot load', () => {
		const hits = [
			hit({ id: 'blocked', download_allowed: false }),
			hit({ id: 'rejected', approved: false }),
			hit({ id: 'taken' }),
			hit({ id: 'better', custom_format_score: 50 })
		];
		expect(sortHits(hits).map((item) => item.id)).toEqual([
			'better',
			'taken',
			'rejected',
			'blocked'
		]);
	});
});

describe('hitMeta', () => {
	it('lists quality, languages, indexer and protocol, without the unknown', () => {
		expect(hitMeta(hit())).toEqual(['WEBDL-1080p', 'German', 'Usenet One', 'Usenet']);
		expect(
			hitMeta(hit({ quality: null, languages: [], indexer: null, protocol: 'torrent' }))
		).toEqual(['Torrent']);
	});
});

describe('ageText', () => {
	it('counts hours below two days and days above', () => {
		expect(ageText(hit({ age_hours: 5.4 }))).toEqual({
			key: 'interventions.releases.age',
			params: { hours: 5 }
		});
		expect(ageText(hit({ age_hours: 72 }))).toEqual({
			key: 'interventions.releases.ageDays',
			params: { days: 3 }
		});
		expect(ageText(hit({ age_hours: null }))).toBeNull();
	});
});
