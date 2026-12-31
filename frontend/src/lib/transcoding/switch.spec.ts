import type { UserInfo } from '#lib/api/auth.ts';
import { ApiError } from '#lib/api/client.ts';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
	getSection: vi.fn<(section: string) => Promise<{ enabled: boolean }>>()
}));
vi.mock('#lib/api/settings.ts', () => api);

const { transcodingSwitch, loadTranscodingSwitch, setTranscodingSwitch } =
	await import('./switch.svelte.ts');

let next = 0;
/** A fresh login per test: the module keeps who is logged in. */
function person(): UserInfo {
	next += 1;
	return { name: `admin-${next}`, method: 'local', role: 'admin' };
}

beforeEach(() => {
	api.getSection.mockReset();
});

describe('transcodingSwitch', () => {
	it('is off until the settings say it is on', async () => {
		const user = person();
		api.getSection.mockResolvedValue({ enabled: true });

		const loaded = loadTranscodingSwitch(user);
		expect(transcodingSwitch.on).toBe(false);
		await loaded;

		expect(api.getSection).toHaveBeenCalledWith('transcoding');
		expect(transcodingSwitch.on).toBe(true);
	});

	it('asks the settings once per login', async () => {
		const user = person();
		api.getSection.mockResolvedValue({ enabled: false });

		await loadTranscodingSwitch(user);
		await loadTranscodingSwitch(user);

		expect(api.getSection).toHaveBeenCalledTimes(1);
		expect(transcodingSwitch.on).toBe(false);
	});

	it('goes off with the login, and asks again for the next one', async () => {
		api.getSection.mockResolvedValue({ enabled: true });
		await loadTranscodingSwitch(person());
		expect(transcodingSwitch.on).toBe(true);

		await loadTranscodingSwitch(null);
		expect(transcodingSwitch.on).toBe(false);

		await loadTranscodingSwitch(person());
		expect(transcodingSwitch.on).toBe(true);
		expect(api.getSection).toHaveBeenCalledTimes(2);
	});

	it('stays off where the settings cannot be read, and tries again next time', async () => {
		const user = person();
		api.getSection.mockRejectedValueOnce(new ApiError(403));

		await loadTranscodingSwitch(user);
		expect(transcodingSwitch.on).toBe(false);

		api.getSection.mockResolvedValue({ enabled: true });
		await loadTranscodingSwitch(user);
		expect(transcodingSwitch.on).toBe(true);
	});

	it('follows the form of the switch at once', async () => {
		const user = person();
		api.getSection.mockResolvedValue({ enabled: false });
		await loadTranscodingSwitch(user);

		setTranscodingSwitch(true);
		expect(transcodingSwitch.on).toBe(true);
		setTranscodingSwitch(false);
		expect(transcodingSwitch.on).toBe(false);
	});
});
