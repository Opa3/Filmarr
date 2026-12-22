import { ApiError } from '#lib/api/client.ts';
import { hasMessage, type Params, type Text } from '#lib/i18n/translate.ts';

/**
 * The message for a reason the backend names by a code: the `code` of an error of the auth API
 * (`AuthErrorDetail`) or the `error` Keycloak's way back puts into the address
 * (`oidc_<reason>`). A code without a message of its own gets the general one.
 */
export function codeText(code: string | null | undefined, params?: Params): Text {
	const key = `auth.error.${code ?? ''}`;
	return hasMessage(key) ? { key, params } : { key: 'auth.error.unknown' };
}

/** What a failed call of the auth API says to a person. */
export function authProblem(cause: unknown): Text {
	if (!(cause instanceof ApiError)) return { key: 'auth.error.unknown' };
	if (cause.status === null) return { key: 'error.network' };
	if (cause.code === 'throttled') {
		const detail = (cause.detail as { detail?: { retry_after?: unknown } }).detail;
		const seconds = typeof detail?.retry_after === 'number' ? detail.retry_after : 60;
		return codeText('throttled', { seconds });
	}
	if (cause.code) return codeText(cause.code);
	return { key: 'error.http', params: { status: cause.status } };
}
