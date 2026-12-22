import { describe, expect, it } from 'vitest';
import { ApiError } from './client.ts';
import { unlessRefused } from './stats.ts';

describe('unlessRefused', () => {
	it('passes the numbers through', async () => {
		await expect(unlessRefused(Promise.resolve({ requests: 3 }))).resolves.toEqual({
			requests: 3
		});
	});

	it('gives null when the server refuses this login', async () => {
		await expect(unlessRefused(Promise.reject(new ApiError(403)))).resolves.toBeNull();
	});

	it('lets every other failure through', async () => {
		await expect(unlessRefused(Promise.reject(new ApiError(500)))).rejects.toThrow('HTTP 500');
		await expect(unlessRefused(Promise.reject(new ApiError(null)))).rejects.toThrow(
			'network error'
		);
	});
});
