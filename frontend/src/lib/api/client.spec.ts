import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	ApiError,
	apiRequest,
	readCookie,
	setSignInAgainHandler,
	setUnauthorizedHandler
} from './client.ts';

function respond(status: number, body?: unknown): typeof fetch {
	return vi.fn(async () =>
		body === undefined
			? new Response(null, { status })
			: new Response(JSON.stringify(body), {
					status,
					headers: { 'Content-Type': 'application/json' }
				})
	) as unknown as typeof fetch;
}

function sentBy(fetchMock: typeof fetch): RequestInit {
	return vi.mocked(fetchMock).mock.calls[0][1] as RequestInit;
}

describe('apiRequest', () => {
	it('requests below /api/v1 and returns the parsed body', async () => {
		const fetchMock = respond(200, { version: '1.0.0' });

		const result = await apiRequest<{ version: string }>('/system/status', { fetch: fetchMock });

		expect(result).toEqual({ version: '1.0.0' });
		expect(fetchMock).toHaveBeenCalledWith('/api/v1/system/status', expect.anything());
	});

	it('throws an ApiError with status and detail on HTTP errors', async () => {
		const error = await apiRequest('/x', { fetch: respond(404, { detail: 'Not Found' }) }).catch(
			(e: unknown) => e
		);

		expect(error).toBeInstanceOf(ApiError);
		expect((error as ApiError).status).toBe(404);
		expect((error as ApiError).detail).toEqual({ detail: 'Not Found' });
	});

	it('reports an unreachable server as ApiError without status', async () => {
		const failing = vi.fn(async () => {
			throw new TypeError('fetch failed');
		}) as unknown as typeof fetch;

		const error = await apiRequest('/x', { fetch: failing }).catch((e: unknown) => e);

		expect(error).toBeInstanceOf(ApiError);
		expect((error as ApiError).status).toBeNull();
	});

	it('returns undefined for 204 No Content', async () => {
		await expect(apiRequest('/x', { fetch: respond(204) })).resolves.toBeUndefined();
	});

	it('keeps an error answer that is not JSON', async () => {
		const plain = vi.fn(
			async () => new Response('Bad Gateway', { status: 502 })
		) as unknown as typeof fetch;

		const error = await apiRequest('/x', { fetch: plain }).catch((e: unknown) => e);

		expect((error as ApiError).status).toBe(502);
		expect((error as ApiError).detail).toBeUndefined();
		expect((error as ApiError).code).toBeUndefined();
	});
});

describe('session handling', () => {
	afterEach(() => {
		setUnauthorizedHandler(null);
		vi.unstubAllGlobals();
	});

	it('sends a JSON body with the content type', async () => {
		const fetchMock = respond(200, {});

		await apiRequest('/x', { method: 'POST', json: { a: 1 }, fetch: fetchMock });

		expect(sentBy(fetchMock).body).toBe('{"a":1}');
		expect(sentBy(fetchMock).headers).toMatchObject({ 'Content-Type': 'application/json' });
	});

	it('sends the CSRF token of the session with requests that change something', async () => {
		vi.stubGlobal('document', { cookie: 'filmarr_session=s; filmarr_csrf=token%2B1' });
		const fetchMock = respond(200, {});

		await apiRequest('/x', { method: 'patch', json: {}, fetch: fetchMock });

		expect(sentBy(fetchMock).method).toBe('PATCH');
		expect(sentBy(fetchMock).headers).toMatchObject({ 'X-CSRF-Token': 'token+1' });
	});

	it('sends no CSRF token with requests that only read', async () => {
		vi.stubGlobal('document', { cookie: 'filmarr_csrf=token' });
		const fetchMock = respond(200, {});

		await apiRequest('/x', { fetch: fetchMock });

		expect(sentBy(fetchMock).headers).not.toHaveProperty('X-CSRF-Token');
	});

	it('calls the unauthorized handler on 401', async () => {
		const handler = vi.fn();
		setUnauthorizedHandler(handler);

		await apiRequest('/x', { fetch: respond(401, { detail: 'not logged in' }) }).catch(() => {});

		expect(handler).toHaveBeenCalledOnce();
	});

	it('leaves 401 alone where it means a wrong password', async () => {
		const handler = vi.fn();
		setUnauthorizedHandler(handler);

		const error = await apiRequest('/auth/login', {
			method: 'POST',
			handleUnauthorized: false,
			fetch: respond(401, { detail: { code: 'invalid_credentials', message: '...' } })
		}).catch((e: unknown) => e);

		expect(handler).not.toHaveBeenCalled();
		expect((error as ApiError).code).toBe('invalid_credentials');
	});

	it('says when the login is too old for a change', async () => {
		const handler = vi.fn();
		setSignInAgainHandler(handler);
		const refuse = (code: string) =>
			apiRequest('/auth/api-key', {
				method: 'POST',
				fetch: respond(403, { detail: { code, message: '...' } })
			}).catch((e: unknown) => e);

		await refuse('other');
		expect(handler).not.toHaveBeenCalled();
		expect(((await refuse('sign_in_again')) as ApiError).status).toBe(403);
		expect(handler).toHaveBeenCalledOnce();
	});

	it('reads cookies by name', () => {
		expect(readCookie('filmarr_csrf', 'theme=dark; filmarr_csrf=abc%3D%3D; x=1')).toBe('abc==');
		expect(readCookie('missing', 'theme=dark')).toBeNull();
	});
});
