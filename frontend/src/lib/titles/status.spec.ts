import { dictionaries } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import { problems, titleStatuses, trackStages } from '#lib/api/titles.ts';
import {
	episodeRange,
	problemLabel,
	stageLabel,
	statusGroups,
	statusLabel,
	stepLabel,
	titleBadge
} from './status.ts';

describe('the words of a title', () => {
	it('exist for every status, problem and step, in German and English', () => {
		const keys = [
			...titleStatuses.map((status) => statusLabel[status]),
			...problems.map((problem) => problemLabel[problem]),
			...trackStages.map((stage) => stageLabel[stage])
		];
		for (const key of keys) {
			expect(dictionaries.de[key], key).toBeTruthy();
			expect(dictionaries.en[key], key).toBeTruthy();
		}
	});

	it('do not say "running" for a step that waits or misses something', () => {
		expect(stepLabel('approved', 'current')).toBe('titles.step.waitingApproval');
		expect(stepLabel('subtitles', 'current')).toBe('titles.step.subtitlesMissing');
		for (const stage of trackStages) {
			if (stage === 'requested') continue; // never the current step
			const key = stepLabel(stage, 'current');
			expect(dictionaries.de[key], key).not.toBe('Läuft');
			expect(dictionaries.en[key], key).toBeTruthy();
		}
		expect(stepLabel('approved', 'done')).toBe('titles.step.done');
	});

	it('name the problem instead of the status of a stuck title', () => {
		expect(titleBadge({ status: 'downloading', problem: 'stalled' })).toEqual({
			label: 'titles.problem.stalled',
			tone: 'danger'
		});
		expect(titleBadge({ status: 'importing', problem: 'import_blocked' }).tone).toBe('warn');
		expect(titleBadge({ status: 'complete', problem: null })).toEqual({
			label: 'titles.status.complete',
			tone: 'ok'
		});
	});

	it('put every status but "removed" into exactly one filter', () => {
		const grouped = Object.values(statusGroups).flat();
		expect(new Set(grouped).size).toBe(grouped.length);
		expect([...grouped, 'removed'].sort()).toEqual([...titleStatuses].sort());
	});
});

describe('episodeRange', () => {
	const episode = (season_number: number, episode_number: number) => ({
		season_number,
		episode_number
	});

	it('joins episodes in a row and keeps gaps and seasons apart', () => {
		expect(
			episodeRange([episode(2, 7), episode(2, 5), episode(2, 6), episode(2, 9), episode(3, 1)])
		).toBe('S02E05–E07, S02E09, S03E01');
	});

	it('is empty without episodes', () => {
		expect(episodeRange([])).toBe('');
	});
});
