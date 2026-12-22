import { afterEach, describe, expect, it, vi } from 'vitest';
import { installWebhook, testConnection, updateConnection } from './connections.ts';

describe('connections', () => {
	afterEach(() => vi.unstubAllGlobals());

	function answering(body: unknown) {
		const fetchMock = vi.fn(async () => new Response(JSON.stringify(body)));
		vi.stubGlobal('fetch', fetchMock);
		return fetchMock;
	}

	it('tests a stored connection without a body when nothing changed', async () => {
		const fetchMock = answering({ ok: true, state: 'ok' });

		await testConnection(3);
		await testConnection(3, {});
		await testConnection(3, { base_url: 'http://elsewhere:7878' });

		const bodies = fetchMock.mock.calls.map(
			(call) => (call as unknown as [string, RequestInit])[1].body
		);
		expect(bodies).toEqual([undefined, undefined, '{"base_url":"http://elsewhere:7878"}']);
		expect(fetchMock).toHaveBeenCalledWith(
			'/api/v1/connections/3/test',
			expect.objectContaining({ method: 'POST' })
		);
	});

	it('switches off with a change and enters the webhook at an address', async () => {
		const fetchMock = answering({});

		await updateConnection(3, { enabled: false });
		await installWebhook(3, { address: 'http://filmarr:8586', replace: true });

		expect(fetchMock).toHaveBeenNthCalledWith(
			1,
			'/api/v1/connections/3',
			expect.objectContaining({ method: 'PATCH', body: '{"enabled":false}' })
		);
		expect(fetchMock).toHaveBeenNthCalledWith(
			2,
			'/api/v1/connections/3/webhook/install',
			expect.objectContaining({
				method: 'POST',
				body: '{"address":"http://filmarr:8586","replace":true}'
			})
		);
	});
});
