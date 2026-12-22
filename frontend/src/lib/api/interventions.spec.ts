import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './client.ts';
import {
	failureOf,
	interventionSearch,
	runOption,
	searchReleases,
	snoozeIntervention
} from './interventions.ts';

describe('interventionSearch', () => {
	it('repeats states and kinds and leaves out what is not asked for', () => {
		expect(interventionSearch({})).toBe('');
		expect(
			interventionSearch({
				states: ['resolved', 'dismissed'],
				kinds: ['stalled'],
				titleId: 7,
				limit: 50,
				offset: 50,
				lang: 'en'
			})
		).toBe('?state=resolved&state=dismissed&kind=stalled&title_id=7&limit=50&offset=50&lang=en');
	});
});

describe('failureOf', () => {
	it('reads code, words, what was done already and the reason', () => {
		const error = new ApiError(502, {
			detail: { code: 'unreachable', message: 'timeout', done: 'removed', reason: null }
		});
		expect(failureOf(error)).toEqual({
			code: 'unreachable',
			message: 'timeout',
			done: 'removed',
			reason: null
		});
	});

	it('knows nothing of codes it does not know, nor of a server out of reach', () => {
		expect(failureOf(new ApiError(409, { detail: { code: 'new' } })).code).toBeNull();
		expect(failureOf(new ApiError(null))).toEqual({
			code: null,
			message: null,
			done: null,
			reason: null
		});
		expect(failureOf(new Error('x')).code).toBeNull();
	});
});

describe('calls', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('sends the choice and reads the intervention of the answer', async () => {
		const fetchMock = vi.fn<typeof fetch>(
			async () => new Response(JSON.stringify({ ok: true, message: 'grabbed', problem: { id: 4 } }))
		);
		vi.stubGlobal('fetch', fetchMock);

		const result = await runOption(4, 'other_release', { release_id: 'abc' }, 'de');
		await snoozeIntervention(4, 24);
		await searchReleases(4, 2);

		expect(result).toEqual({ ok: true, message: 'grabbed', intervention: { id: 4 } });
		const calls = fetchMock.mock.calls.map(([url, init]) => [url, init?.method, init?.body]);
		expect(calls).toEqual([
			['/api/v1/problems/4/actions/other_release?lang=de', 'POST', '{"release_id":"abc"}'],
			['/api/v1/problems/4/snooze', 'POST', '{"hours":24}'],
			['/api/v1/problems/4/releases?season=2', 'GET', undefined]
		]);
	});
});
