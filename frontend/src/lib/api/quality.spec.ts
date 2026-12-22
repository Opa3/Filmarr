import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './client.ts';
import {
	applyQuality,
	getQualityStatus,
	planQualityApply,
	qualityCode,
	syncQuality
} from './quality.ts';

describe('calls', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('asks for the status and the plan, and sends sync and apply as posts', async () => {
		const fetchMock = vi.fn<typeof fetch>(async () => new Response('{}'));
		vi.stubGlobal('fetch', fetchMock);

		await getQualityStatus();
		await planQualityApply();
		await syncQuality();
		await applyQuality();

		const calls = fetchMock.mock.calls.map(([url, init]) => [url, init?.method]);
		expect(calls).toEqual([
			['/api/v1/quality', 'GET'],
			['/api/v1/quality/apply/plan', 'GET'],
			['/api/v1/quality/sync', 'POST'],
			['/api/v1/quality/apply', 'POST']
		]);
	});
});

describe('qualityCode', () => {
	it('reads the reason of a refusal', () => {
		expect(qualityCode(new ApiError(409, { detail: { code: 'disabled', message: 'off' } }))).toBe(
			'disabled'
		);
		expect(
			qualityCode(new ApiError(502, { detail: { code: 'unreachable', message: 'Sonarr: down' } }))
		).toBe('unreachable');
		expect(qualityCode(new ApiError(409, { detail: { code: 'busy', message: 'running' } }))).toBe(
			'busy'
		);
	});

	it('knows nothing of codes it does not know, nor of a server out of reach', () => {
		expect(qualityCode(new ApiError(409, { detail: { code: 'new' } }))).toBeNull();
		expect(qualityCode(new ApiError(422, { detail: [{ msg: 'x' }] }))).toBeNull();
		expect(qualityCode(new ApiError(null))).toBeNull();
		expect(qualityCode(new Error('x'))).toBeNull();
	});
});
