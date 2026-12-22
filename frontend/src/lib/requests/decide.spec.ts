import { dictionaries } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import { decisionText } from './decide.ts';

describe('decisionText', () => {
	it('names the CSRF protection of Seerr', () => {
		expect(decisionText({ code: 'csrf', message: 'CSRF', reason: null }).key).toBe(
			'requests.decide.csrf'
		);
	});

	it('says that somebody decided already, else what Seerr said', () => {
		expect(
			decisionText({ code: 'refused', message: 'only a pending one', reason: 'wrong_state' })
		).toEqual({ key: 'requests.decide.decided' });
		expect(decisionText({ code: 'refused', message: 'Quota', reason: 'quota_exceeded' })).toEqual({
			key: 'requests.decide.refused',
			params: { message: 'Quota' }
		});
	});

	it('has words for every case in both languages', () => {
		const codes = [
			'unknown_request',
			'gone',
			'no_seerr',
			'refused',
			'csrf',
			'auth',
			'unreachable',
			null
		] as const;
		for (const code of codes) {
			const { key } = decisionText({ code, message: null, reason: null });
			expect(dictionaries.de[key], String(code)).toBeTruthy();
			expect(dictionaries.en[key], String(code)).toBeTruthy();
		}
	});
});
