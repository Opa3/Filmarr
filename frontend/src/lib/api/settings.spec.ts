import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './client.ts';
import { fieldErrors, getSection, updateSection, type GeneralSettings } from './settings.ts';

describe('fieldErrors', () => {
	it('maps validation errors to field names', () => {
		const error = new ApiError(422, {
			detail: [
				{ type: 'value_error', loc: ['body', 'public_url'], msg: 'must start with http://' },
				{ type: 'missing', loc: ['body', 'mappings', 0, 'value'], msg: 'Field required' },
				{ type: 'value_error', loc: ['body', 'public_url'], msg: 'second error for the field' },
				{ type: 'value_error', loc: ['body'], msg: 'belongs to no field' }
			]
		});

		expect(fieldErrors(error)).toEqual({
			public_url: 'must start with http://',
			'mappings.0.value': 'Field required',
			'': 'belongs to no field'
		});
	});

	it('finds no field errors in other failures', () => {
		expect(fieldErrors(new ApiError(500, { detail: 'boom' }))).toEqual({});
		expect(fieldErrors(new ApiError(422, { detail: 'not a list' }))).toEqual({});
		expect(fieldErrors(new Error('x'))).toEqual({});
	});
});

describe('sections', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('reads a section and sends changes as JSON', async () => {
		const fetchMock = vi.fn(
			async () => new Response(JSON.stringify({ public_url: 'https://filmarr.example.test' }))
		);
		vi.stubGlobal('fetch', fetchMock);

		const read = await getSection<GeneralSettings>('general');
		await updateSection<GeneralSettings>('general', { public_url: '' });

		expect(read.public_url).toBe('https://filmarr.example.test');
		expect(fetchMock).toHaveBeenNthCalledWith(
			1,
			'/api/v1/settings/general',
			expect.objectContaining({ method: 'GET' })
		);
		expect(fetchMock).toHaveBeenNthCalledWith(
			2,
			'/api/v1/settings/general',
			expect.objectContaining({ method: 'PATCH', body: '{"public_url":""}' })
		);
	});
});
