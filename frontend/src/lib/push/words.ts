import { ApiError } from '#lib/api/client.ts';
import { problemOf } from '#lib/api/problems.ts';
import type { MessageKey, Params } from '#lib/i18n/translate.ts';
import {
	NoServiceWorkerError,
	PushDeniedError,
	describeBrowser,
	type PushSupport
} from './client.ts';

/* Web Push on this device in words, for the card of the channel "Web-Push". */

type Translate = (key: MessageKey, params?: Params) => string;

/** Why this browser cannot get push messages. */
export const pushSupportText: Record<Exclude<PushSupport, 'supported'>, MessageKey> = {
	unsupported: 'notifications.push.unsupported',
	insecure: 'notifications.push.insecure',
	needs_install: 'notifications.push.needsInstall'
};

/** The name of this device in the list of devices: its browser, and on which system. */
export function deviceName(userAgent: string, t: Translate): string {
	const { browser, system } = describeBrowser(userAgent);
	return system ? t('notifications.push.deviceName', { browser, system }) : browser;
}

/** What went wrong while subscribing or unsubscribing this browser. */
export function pushProblem(cause: unknown, t: Translate): string {
	if (cause instanceof PushDeniedError) return t('notifications.push.denied');
	if (cause instanceof NoServiceWorkerError) return t('notifications.push.noWorker');
	if (cause instanceof ApiError) {
		const problem = problemOf(cause);
		if (problem.message) return problem.message;
		return problem.status === null
			? t('error.network')
			: t('error.http', { status: problem.status });
	}
	// The browser or its push service refused (a DOMException): its own words.
	const reason = cause instanceof Error && cause.message ? cause.message : String(cause);
	return t('notifications.push.failed', { reason });
}
