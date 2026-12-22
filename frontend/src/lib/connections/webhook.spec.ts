import { describe, expect, it } from 'vitest';
import { filmarrAddress, isAddress, webhookUrl } from './webhook.ts';

describe('webhook address', () => {
	it('prefers the address from the settings over the one of the browser', () => {
		expect(filmarrAddress('https://filmarr.example/', 'http://localhost:8586')).toBe(
			'https://filmarr.example'
		);
		expect(filmarrAddress('', 'http://localhost:8586')).toBe('http://localhost:8586');
		expect(filmarrAddress(null, 'http://localhost:8586')).toBe('http://localhost:8586');
	});

	it('puts the path behind the address', () => {
		expect(webhookUrl(' http://filmarr:8586/ ', '/api/hooks/radarr')).toBe(
			'http://filmarr:8586/api/hooks/radarr'
		);
	});

	it('knows an address when it sees one', () => {
		expect(isAddress('http://filmarr:8586')).toBe(true);
		expect(isAddress('filmarr:8586')).toBe(false);
		expect(isAddress('http://film arr')).toBe(false);
	});
});
