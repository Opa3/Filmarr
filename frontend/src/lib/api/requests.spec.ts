import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './client.ts';
import { approveRequest, decisionProblem, declineRequest, requestSearch } from './requests.ts';

describe('requestSearch', () => {
	it('leaves out what is not asked for', () => {
		expect(requestSearch({ only: 'all' })).toBe('');
		expect(
			requestSearch({ only: 'waiting', kind: 'series', requestedBy: 'Mara', limit: 50, offset: 50 })
		).toBe('?only=waiting&kind=series&requested_by=Mara&limit=50&offset=50');
	});
});

describe('decisionProblem', () => {
	it('reads the code, the words of Seerr and the reason', () => {
		const error = new ApiError(409, {
			detail: { code: 'refused', message: 'only a pending one', reason: 'wrong_state' }
		});
		expect(decisionProblem(error)).toEqual({
			code: 'refused',
			message: 'only a pending one',
			reason: 'wrong_state'
		});
	});

	it('knows nothing of codes it does not know, nor of a server out of reach', () => {
		expect(decisionProblem(new ApiError(502, { detail: { code: 'new' } })).code).toBeNull();
		expect(decisionProblem(new ApiError(500, { detail: 'boom' }))).toEqual({
			code: null,
			message: 'boom',
			reason: null
		});
		expect(decisionProblem(new ApiError(null))).toEqual({
			code: null,
			message: null,
			reason: null
		});
	});
});

describe('deciding', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('approves, and declines with the reason, trimmed, or without one', async () => {
		const fetchMock = vi.fn<typeof fetch>(
			async () => new Response(JSON.stringify({ id: 3, status: 'approved', message: '' }))
		);
		vi.stubGlobal('fetch', fetchMock);

		await approveRequest(3);
		await declineRequest(3, '  haben wir  ');
		await declineRequest(3, ' ');

		const calls = fetchMock.mock.calls.map(([url, init]) => [url, init?.method, init?.body]);
		expect(calls).toEqual([
			['/api/v1/requests/3/approve', 'POST', undefined],
			['/api/v1/requests/3/decline', 'POST', '{"reason":"haben wir"}'],
			['/api/v1/requests/3/decline', 'POST', '{}']
		]);
	});
});
