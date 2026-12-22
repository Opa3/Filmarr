/** `GET /healthz`: answers without a login as long as the service and its database work. */
export async function isHealthy(fetchImpl: typeof fetch = fetch): Promise<boolean> {
	try {
		const response = await fetchImpl('/healthz', { headers: { Accept: 'application/json' } });
		if (!response.ok) return false;
		const body = (await response.json()) as { status?: unknown };
		return body.status === 'ok';
	} catch {
		return false;
	}
}
