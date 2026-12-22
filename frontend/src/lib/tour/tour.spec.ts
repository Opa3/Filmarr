import type { UserInfo } from '#lib/api/auth.ts';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const account = vi.hoisted(() => ({
	seen: new Set<string>(),
	settle: Promise.resolve(),
	hasSeen: vi.fn((hint: string) => account.seen.has(hint)),
	markSeen: vi.fn((hint: string) => void account.seen.add(hint)),
	whenSettled: vi.fn(() => account.settle)
}));
vi.mock('#lib/account/account.svelte.ts', () => account);

const { tour } = await import('./tour.svelte.ts');

let next = 0;
/** A fresh login per test: the tour offers itself once per login and page load. */
function person(): UserInfo {
	next += 1;
	return { name: `person-${next}`, method: 'local', role: 'admin' };
}

beforeEach(() => {
	tour.end();
	account.seen.clear();
	account.settle = Promise.resolve();
	account.markSeen.mockClear();
});

describe('tour', () => {
	it('offers itself to someone who has not seen it, once the account answered', async () => {
		let answer = (): void => {};
		account.settle = new Promise((done) => (answer = done));
		tour.offer(person());
		expect(tour.step).toBeNull();

		answer();
		await account.settle;
		await Promise.resolve();
		expect(tour.step?.id).toBe('welcome');
	});

	it('stays away when the account says it was seen', async () => {
		account.seen.add('tour');
		tour.offer(person());
		await Promise.resolve();
		expect(tour.step).toBeNull();
	});

	it('offers itself only once per login', async () => {
		const user = person();
		tour.offer(user);
		await Promise.resolve();
		tour.end();
		account.seen.clear();

		tour.offer(user);
		await Promise.resolve();
		expect(tour.step).toBeNull();
	});

	it('goes forth and back, and counts as seen once it ends', () => {
		const user = person();
		tour.start(user);
		tour.back();
		expect(tour.step?.id).toBe('welcome');
		tour.next();
		expect(tour.step?.id).toBe('overview');
		tour.back();
		expect(tour.step?.id).toBe('welcome');

		for (let step = 0; step < tour.steps.length; step += 1) tour.next();
		expect(tour.step).toBeNull();
		expect(account.markSeen).toHaveBeenCalledWith('tour', user);
	});

	it('starts again from the account menu for someone who has seen it', () => {
		account.seen.add('tour');
		tour.start(person());
		expect(tour.step?.id).toBe('welcome');
	});
});
