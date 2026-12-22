import { describe, expect, it, vi } from 'vitest';
import { InterventionCount } from './count.svelte.ts';

describe('InterventionCount', () => {
	it('keeps the number of open interventions, and the last one when asking fails', async () => {
		const load = vi.fn<() => Promise<number>>();
		load.mockResolvedValueOnce(3).mockRejectedValueOnce(new Error('offline'));
		const count = new InterventionCount(load);

		expect(count.count).toBeNull();
		await count.refresh();
		expect(count.count).toBe(3);
		await count.refresh();
		expect(count.count).toBe(3);
		expect(count.label).toBe('interventions.badge');
	});
});
