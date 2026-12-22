import { describe, expect, it } from 'vitest';
import { ApiError } from './client.ts';
import { problemOf } from './problems.ts';

describe('problemOf', () => {
	it('reads plain text', () => {
		const problem = problemOf(new ApiError(409, { detail: 'Die Aufgabe ist schon beendet' }));
		expect(problem).toEqual({ status: 409, message: 'Die Aufgabe ist schon beendet' });
	});

	it('reads the message of an error with a code', () => {
		const problem = problemOf(
			new ApiError(409, { detail: { code: 'lockout', message: 'you would lock yourself out' } })
		);
		expect(problem).toEqual({ status: 409, message: 'you would lock yourself out' });
	});

	it('joins field errors without the pydantic prefix', () => {
		const problem = problemOf(
			new ApiError(422, {
				detail: [
					{ loc: ['body', 'public_url'], msg: 'Value error, must start with http://' },
					{ loc: ['body', 'x'], msg: 'unknown setting' }
				]
			})
		);
		expect(problem.message).toBe('must start with http://; unknown setting');
	});

	it('has no message where the backend names fields only', () => {
		const problem = problemOf(new ApiError(422, { detail: { issuer_url: 'not reachable' } }));
		expect(problem).toEqual({ status: 422, message: null });
	});

	it('has no message for network errors and foreign errors', () => {
		expect(problemOf(new ApiError(null))).toEqual({ status: null, message: null });
		expect(problemOf(new Error('boom'))).toEqual({ status: null, message: null });
	});
});
