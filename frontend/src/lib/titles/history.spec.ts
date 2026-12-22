import { dictionaries } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import { describeHistory, historyTypes } from './history.ts';

describe('describeHistory', () => {
	it('has a sentence for every event of titles in both languages', () => {
		for (const type of historyTypes) {
			const { text } = describeHistory({ event_type: type, data: {} });
			expect(dictionaries.de[text.key], type).toBeTruthy();
			expect(dictionaries.en[text.key], type).toBeTruthy();
		}
	});

	it('names who asked and which seasons', () => {
		const described = describeHistory({
			event_type: 'request.created',
			data: { requested_by: 'Alex', seasons: [2, 1], is_4k: false }
		});

		expect(described.text).toEqual({
			key: 'titles.event.request.createdBy',
			params: { person: 'Alex' }
		});
		expect(described.detail).toEqual(['S02, S01']);
		expect(described.tone).toBe('warn');
	});

	it('names who declined and why', () => {
		const described = describeHistory({
			event_type: 'request.declined',
			data: { decided_by: 'Alex', reason: 'Haben wir schon' }
		});

		expect(described.text).toEqual({
			key: 'titles.event.request.declinedBy',
			params: { person: 'Alex' }
		});
		expect(described.detail).toEqual(['Haben wir schon']);
	});

	it('shows the episodes and the release of a grab, and the reason of a failure', () => {
		const grabbed = describeHistory({
			event_type: 'release.grabbed',
			data: {
				release: 'Severance.S02.1080p',
				quality: 'WEBDL-1080p',
				indexer: 'Demo',
				episodes: [
					{ season: 2, episode: 1 },
					{ season: 2, episode: 2 }
				]
			}
		});
		expect(grabbed.detail).toEqual(['S02E01–E02', 'Severance.S02.1080p', 'WEBDL-1080p', 'Demo']);

		const failed = describeHistory({
			event_type: 'download.failed',
			data: { release: 'X', reason: 'No seeders' }
		});
		expect(failed.detail).toEqual(['X', 'No seeders']);
		expect(failed.tone).toBe('danger');
	});

	it('counts new episodes of a series in Jellyfin, but not on its first arrival', () => {
		expect(
			describeHistory({ event_type: 'title.available', data: { episodes: 16, new_episodes: 6 } })
				.text
		).toEqual({ key: 'titles.event.title.availableEpisodes', params: { count: '6' } });
		expect(
			describeHistory({ event_type: 'title.available', data: { episodes: 9, new_episodes: 9 } })
				.text.key
		).toBe('titles.event.title.available');
	});

	it('shows an unknown event by its name', () => {
		expect(describeHistory({ event_type: 'title.renamed', data: {} }).text).toEqual({
			key: 'titles.event.other',
			params: { type: 'title.renamed' }
		});
	});
});
