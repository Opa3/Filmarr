import { afterEach, describe, expect, it, vi } from 'vitest';
import { listDeliveries, removeDevice, testChannel } from './notifications.ts';

function answering(body: unknown, status = 200) {
	const fetchMock = vi.fn(
		async () =>
			new Response(status === 204 ? null : JSON.stringify(body), {
				status,
				headers: { 'Content-Type': 'application/json' }
			})
	);
	vi.stubGlobal('fetch', fetchMock);
	return fetchMock;
}

describe('notifications API', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('sends the values of the form to the test of a channel', async () => {
		const fetchMock = answering({ ok: false, message: 'matrix: not filled in: room' });

		const result = await testChannel('matrix', { homeserver_url: 'https://matrix.example.org' });

		expect(result).toEqual({
			ok: false,
			message: 'matrix: not filled in: room',
			version: null,
			instance_name: null
		});
		const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
		expect(url).toBe('/api/v1/notifications/channels/matrix/test');
		expect(init.method).toBe('POST');
		expect(JSON.parse(String(init.body))).toEqual({ homeserver_url: 'https://matrix.example.org' });
	});

	it('asks the log for a page and a filter', async () => {
		const fetchMock = answering([]);

		await listDeliveries();
		await listDeliveries({ status: 'failed', limit: 50, offset: 50 });

		expect(fetchMock.mock.calls.map((call) => (call as unknown as [string])[0])).toEqual([
			'/api/v1/notifications/deliveries',
			'/api/v1/notifications/deliveries?status=failed&limit=50&offset=50'
		]);
	});

	it('unsubscribes a device by its number', async () => {
		const fetchMock = answering(null, 204);

		await removeDevice(7);

		const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
		expect(url).toBe('/api/v1/notifications/push/devices/7');
		expect(init.method).toBe('DELETE');
	});
});
