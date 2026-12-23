import { dictionaries } from '#lib/i18n/translate.ts';
import { describeHistory } from '#lib/titles/history.ts';
import { describe, expect, it } from 'vitest';
import { describeIntervention } from './history.ts';

describe('describeIntervention', () => {
	it('names the steps of an intervention in the history of a title', () => {
		expect(
			describeHistory({
				event_type: 'problem.opened',
				data: { problem: 'stalled', release: 'Perfect.Days.2023' }
			})
		).toEqual({
			text: { key: 'interventions.event.problem.opened' },
			tone: 'warn',
			detail: ['Perfect.Days.2023']
		});
		expect(describeHistory({ event_type: 'action.download_removed', data: {} }).tone).toBe('muted');
	});

	it('names the stuck download Filmarr let go of by itself', () => {
		expect(
			describeHistory({
				event_type: 'problem.healed',
				data: { problem: 'stalled', release: 'Perfect.Days.2023.1080p' }
			})
		).toEqual({
			text: { key: 'interventions.event.problem.healed' },
			tone: 'busy',
			detail: ['Perfect.Days.2023.1080p']
		});
	});

	it('says where a title was deleted from and whether the files went too', () => {
		expect(
			describeHistory({
				event_type: 'action.title_deleted',
				data: { service: 'sonarr', files: true, path: '/tv/Severance' }
			})
		).toEqual({
			text: {
				key: 'interventions.event.action.title_deleted.files',
				params: { service: 'Sonarr' }
			},
			tone: 'muted',
			detail: ['/tv/Severance']
		});
		expect(
			describeIntervention({ event_type: 'action.title_deleted', data: { service: 'radarr' } })
				?.text
		).toEqual({ key: 'interventions.event.action.title_deleted', params: { service: 'Radarr' } });
	});

	it('names the seasons that went, and says when only the monitoring stopped', () => {
		expect(
			describeHistory({
				event_type: 'action.seasons_deleted',
				data: { service: 'sonarr', seasons: [1, 2], files: true }
			})
		).toEqual({
			text: { key: 'interventions.event.action.seasons_deleted', params: { seasons: '1, 2' } },
			tone: 'muted',
			detail: []
		});
		expect(
			describeIntervention({
				event_type: 'action.seasons_deleted',
				data: { seasons: [3], files: false }
			})
		).toMatchObject({
			text: { key: 'interventions.event.action.seasons_deleted.failed', params: { seasons: '3' } },
			tone: 'warn'
		});
	});

	it('says when a file is gone and nothing was searched after it', () => {
		const release = 'Inception.2010.1080p-BAD';
		expect(
			describeIntervention({ event_type: 'action.file_replaced', data: { release, search: true } })
		).toEqual({
			text: { key: 'interventions.event.action.file_replaced' },
			tone: 'busy',
			detail: [release]
		});
		const failed = describeIntervention({
			event_type: 'action.file_replaced',
			data: { release, search: false }
		});
		expect(failed).toMatchObject({
			text: { key: 'interventions.event.action.file_replaced.failed' },
			tone: 'warn'
		});
		expect(dictionaries.de['interventions.event.action.file_replaced.failed']).toBeTruthy();
	});

	it('leaves other events alone', () => {
		expect(describeIntervention({ event_type: 'action.webhook_installed', data: {} })).toBeNull();
		expect(describeHistory({ event_type: 'action.webhook_installed', data: {} }).text.key).toBe(
			'titles.event.other'
		);
	});

	it('has words for every event it knows, in both languages', () => {
		const types = [
			'problem.opened',
			'problem.reopened',
			'problem.resolved',
			'problem.snoozed',
			'problem.dismissed',
			'problem.healed',
			'action.import_started',
			'action.release_grabbed',
			'action.request_retried',
			'action.file_replaced',
			'action.release_unblocked',
			'action.title_deleted',
			'action.seasons_deleted'
		];
		for (const type of types) {
			const key = describeIntervention({ event_type: type, data: {} })?.text.key;
			expect(key, type).toBeTruthy();
			if (!key) continue;
			expect(dictionaries.de[key], type).toBeTruthy();
			expect(dictionaries.en[key], type).toBeTruthy();
		}
	});
});
