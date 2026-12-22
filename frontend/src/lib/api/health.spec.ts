import { describe, expect, it, vi } from 'vitest';
import { isHealthy } from './health.ts';

function respond(status: number, body: unknown): typeof fetch {
	return vi.fn(
		async () => new Response(JSON.stringify(body), { status })
	) as unknown as typeof fetch;
}

describe('isHealthy', () => {
	it('is true when the service says ok', async () => {
		expect(await isHealthy(respond(200, { status: 'ok' }))).toBe(true);
	});

	it('is false on an error answer', async () => {
		expect(await isHealthy(respond(500, { detail: 'broken' }))).toBe(false);
	});

	it('is false when the service cannot be reached', async () => {
		const failing = vi.fn(async () => {
			throw new TypeError('fetch failed');
		}) as unknown as typeof fetch;

		expect(await isHealthy(failing)).toBe(false);
	});
});
