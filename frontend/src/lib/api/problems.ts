import { ApiError } from './client.ts';

/** Why the API refused a request, in words for a person. */
export interface Problem {
	/** `null` if the server could not be reached. */
	status: number | null;
	/** What the backend said, `null` if it said nothing a person can read. */
	message: string | null;
}

/**
 * Read an error of `apiRequest`. FastAPI puts the reason under `detail`: plain text, an object
 * with `message` (the errors of the login, `AuthErrorDetail` in api/v1/auth.py), or a list of
 * field errors.
 */
export function problemOf(error: unknown): Problem {
	const problem: Problem = { status: null, message: null };
	if (!(error instanceof ApiError)) return problem;
	problem.status = error.status;
	const body = error.detail as { detail?: unknown } | undefined;
	const detail = body?.detail;
	if (typeof detail === 'string') {
		problem.message = detail;
	} else if (Array.isArray(detail)) {
		const messages = detail
			.map((item) =>
				typeof item === 'object' && item !== null ? (item as { msg?: unknown }).msg : null
			)
			.filter((msg): msg is string => typeof msg === 'string')
			.map((msg) => msg.replace(/^Value error, /, ''));
		if (messages.length > 0) problem.message = messages.join('; ');
	} else if (typeof detail === 'object' && detail !== null) {
		const { message } = detail as { message?: unknown };
		if (typeof message === 'string') problem.message = message;
	}
	return problem;
}
