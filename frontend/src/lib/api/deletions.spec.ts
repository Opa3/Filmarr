import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './client.ts';
import { deleteTitle, deletionCode, planDeletion, type DeletionPlan } from './deletions.ts';

const plan: DeletionPlan = {
	title_id: 9,
	name: 'Drive My Car',
	kind: 'movie',
	year: 2021,
	service: 'radarr',
	files: true,
	path: '/movies/Drive My Car (2021)',
	size_bytes: 9_200_000_000,
	file_count: 1,
	seasons: [],
	confirm: 'c0ffee00c0ffee00',
	expires_at: '2026-12-10T12:10:00Z'
};

describe('calls', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('asks for the plan first and deletes with its code', async () => {
		const fetchMock = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(plan)));
		vi.stubGlobal('fetch', fetchMock);

		await planDeletion(9, true);
		await deleteTitle(plan);

		const calls = fetchMock.mock.calls.map(([url, init]) => [url, init?.method, init?.body]);
		expect(calls).toEqual([
			['/api/v1/deletions/plan', 'POST', '{"title_id":9,"files":true}'],
			['/api/v1/deletions', 'POST', '{"title_id":9,"files":true,"confirm":"c0ffee00c0ffee00"}']
		]);
	});

	it('names the seasons when only they go', async () => {
		const fetchMock = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(plan)));
		vi.stubGlobal('fetch', fetchMock);

		await planDeletion(9, true, [2]);
		await deleteTitle({ ...plan, kind: 'series', service: 'sonarr', seasons: [2] });

		const bodies = fetchMock.mock.calls.map(([, init]) => init?.body);
		expect(bodies).toEqual([
			'{"title_id":9,"files":true,"seasons":[2]}',
			'{"title_id":9,"files":true,"seasons":[2],"confirm":"c0ffee00c0ffee00"}'
		]);
	});
});

describe('deletionCode', () => {
	it('reads the code of a refusal', () => {
		const error = new ApiError(409, { detail: { code: 'changed', message: 'size' } });
		expect(deletionCode(error)).toBe('changed');
	});

	it('knows nothing of codes it does not know, nor of a server out of reach', () => {
		expect(deletionCode(new ApiError(409, { detail: { code: 'new' } }))).toBeNull();
		expect(deletionCode(new ApiError(422, { detail: [{ msg: 'x' }] }))).toBeNull();
		expect(deletionCode(new ApiError(null))).toBeNull();
		expect(deletionCode(new Error('x'))).toBeNull();
	});
});
