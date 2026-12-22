import { describe, expect, it } from 'vitest';
import { ApiError } from '#lib/api/client.ts';
import { hasMessage, translate, type MessageKey, type Params } from '#lib/i18n/translate.ts';
import { NoServiceWorkerError, PushDeniedError } from './client.ts';
import { deviceName, pushProblem, pushSupportText } from './words.ts';

const t = (key: MessageKey, params?: Params) => translate('de', key, params);

describe('deviceName', () => {
	it('names browser and system', () => {
		expect(
			deviceName('Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0', t)
		).toBe('Firefox auf Linux');
		expect(deviceName('curl/8.0', t)).toBe('Browser');
	});
});

describe('pushProblem', () => {
	it('says what blocked push', () => {
		expect(pushProblem(new PushDeniedError(), t)).toBe(t('notifications.push.denied'));
		expect(pushProblem(new NoServiceWorkerError(), t)).toBe(t('notifications.push.noWorker'));
		expect(
			pushProblem(
				new ApiError(422, { detail: [{ loc: ['body', 'endpoint'], msg: 'unknown push service' }] }),
				t
			)
		).toBe('unknown push service');
		expect(pushProblem(new ApiError(500), t)).toBe(t('error.http', { status: 500 }));
		expect(pushProblem(new ApiError(null), t)).toBe(t('error.network'));
		expect(pushProblem(new Error('push service not available'), t)).toBe(
			'Der Browser hat abgelehnt: push service not available'
		);
	});
});

describe('pushSupportText', () => {
	it('has a text for every reason', () => {
		for (const key of Object.values(pushSupportText)) expect(hasMessage(key)).toBe(true);
	});
});
