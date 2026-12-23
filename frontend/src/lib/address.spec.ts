import { beforeEach, describe, expect, it, vi } from 'vitest';
import { addressParams } from './address';

const page = vi.hoisted(() => ({
	url: new URL('https://filmarr.example.com/titles'),
	shallow: null as { url: URL } | null
}));
vi.mock('$app/state', () => ({ page }));

beforeEach(() => {
	page.url = new URL('https://filmarr.example.com/titles?q=opened');
	page.shallow = null;
});

describe('addressParams', () => {
	it('reads the address the page was opened with', () => {
		expect(addressParams().get('q')).toBe('opened');
	});

	it('reads the filters a shallow goto wrote, which page.url does not know', () => {
		page.shallow = { url: new URL('https://filmarr.example.com/titles?q=typed&sort=added') };
		expect(addressParams().toString()).toBe('q=typed&sort=added');
	});

	it('is what every page reads that writes its filters with a shallow goto', () => {
		const pages = import.meta.glob<string>('/src/routes/**/+page.svelte', {
			query: '?raw',
			import: 'default',
			eager: true
		});
		const shallow = Object.entries(pages).filter(([, source]) => source.includes('shallow: true'));
		expect(shallow.length).toBeGreaterThan(0);
		for (const [path, source] of shallow) {
			expect(source, path).not.toContain('page.url.searchParams');
		}
	});
});
