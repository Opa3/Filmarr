import { ApiError } from '#lib/api/client.ts';
import { i18n } from '#lib/i18n/index.svelte.ts';
import { beforeEach, describe, expect, it } from 'vitest';
import { describeProblem } from './problem.ts';

describe('describeProblem', () => {
	beforeEach(() => {
		i18n.locale = 'en';
	});

	it("passes on the backend's own words", () => {
		const cause = new ApiError(422, { detail: [{ msg: 'Value error, too small' }] });

		expect(describeProblem(cause)).toBe('too small');
	});

	it('names the status when the backend says nothing readable', () => {
		expect(describeProblem(new ApiError(500))).toContain('500');
	});

	it('says that Filmarr is not reachable without an answer', () => {
		expect(describeProblem(new ApiError(null))).toBe(describeProblem(new Error('offline')));
	});
});
