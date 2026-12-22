import { ApiError } from '#lib/api/client.ts';
import { describe, expect, it } from 'vitest';
import { authProblem, codeText } from './errors.ts';

function refused(status: number, detail: Record<string, unknown>): ApiError {
	return new ApiError(status, { detail });
}

describe('codeText', () => {
	it('finds the message of a code of the backend', () => {
		expect(codeText('invalid_credentials')).toEqual({
			key: 'auth.error.invalid_credentials',
			params: undefined
		});
		expect(codeText('oidc_state').key).toBe('auth.error.oidc_state');
	});

	it('falls back to the general message for a code it does not know', () => {
		expect(codeText('oidc_something_new')).toEqual({ key: 'auth.error.unknown' });
		expect(codeText(null)).toEqual({ key: 'auth.error.unknown' });
	});
});

describe('authProblem', () => {
	it('says when Filmarr could not be reached', () => {
		expect(authProblem(new ApiError(null))).toEqual({ key: 'error.network' });
	});

	it('names the reason the backend gave', () => {
		const lockout = refused(409, { code: 'lockout', message: 'would lock out' });

		expect(authProblem(lockout).key).toBe('auth.error.lockout');
	});

	it('says how long to wait after too many attempts', () => {
		const throttled = refused(429, { code: 'throttled', message: 'wait', retry_after: 42 });

		expect(authProblem(throttled)).toEqual({
			key: 'auth.error.throttled',
			params: { seconds: 42 }
		});
		expect(authProblem(refused(429, { code: 'throttled' })).params).toEqual({ seconds: 60 });
	});

	it('gives the status where the backend named no reason', () => {
		expect(authProblem(new ApiError(500, 'boom'))).toEqual({
			key: 'error.http',
			params: { status: 500 }
		});
	});

	it('does not know what to say about anything else', () => {
		expect(authProblem(new TypeError('x'))).toEqual({ key: 'auth.error.unknown' });
	});
});
