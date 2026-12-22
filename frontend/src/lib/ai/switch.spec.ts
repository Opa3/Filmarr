import type { UserInfo } from '#lib/api/auth.ts';
import { ApiError } from '#lib/api/client.ts';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
	getSection: vi.fn<(section: string) => Promise<{ enabled: boolean }>>()
}));
vi.mock('#lib/api/settings.ts', () => api);

const {
	adviceSwitch,
	loadAdviceSwitch,
	loadSuggestionsSwitch,
	setAdviceSwitch,
	setSuggestionsSwitch,
	suggestionsSwitch
} = await import('./switch.svelte.ts');

let next = 0;
/** A fresh login per test: the module keeps who is logged in. */
function person(): UserInfo {
	next += 1;
	return { name: `admin-${next}`, method: 'local', role: 'admin' };
}

beforeEach(() => {
	api.getSection.mockReset();
});

describe('suggestionsSwitch', () => {
	it('is off until the settings say it is on', async () => {
		api.getSection.mockResolvedValue({ enabled: true });

		const loaded = loadSuggestionsSwitch(person());
		expect(suggestionsSwitch.on).toBe(false);
		await loaded;

		expect(api.getSection).toHaveBeenCalledWith('suggestions');
		expect(suggestionsSwitch.on).toBe(true);
	});

	it('asks the settings once per login', async () => {
		const user = person();
		api.getSection.mockResolvedValue({ enabled: false });

		await loadSuggestionsSwitch(user);
		await loadSuggestionsSwitch(user);

		expect(api.getSection).toHaveBeenCalledTimes(1);
		expect(suggestionsSwitch.on).toBe(false);
	});

	it('goes off with the login, and asks again for the next one', async () => {
		api.getSection.mockResolvedValue({ enabled: true });
		await loadSuggestionsSwitch(person());
		expect(suggestionsSwitch.on).toBe(true);

		await loadSuggestionsSwitch(null);
		expect(suggestionsSwitch.on).toBe(false);

		await loadSuggestionsSwitch(person());
		expect(suggestionsSwitch.on).toBe(true);
		expect(api.getSection).toHaveBeenCalledTimes(2);
	});

	it('stays off where the settings cannot be read, and tries again next time', async () => {
		const user = person();
		api.getSection.mockRejectedValueOnce(new ApiError(403));

		await loadSuggestionsSwitch(user);
		expect(suggestionsSwitch.on).toBe(false);

		api.getSection.mockResolvedValue({ enabled: true });
		await loadSuggestionsSwitch(user);
		expect(suggestionsSwitch.on).toBe(true);
	});

	it('follows the form of the switch at once', async () => {
		const user = person();
		api.getSection.mockResolvedValue({ enabled: false });
		await loadSuggestionsSwitch(user);

		setSuggestionsSwitch(true);
		expect(suggestionsSwitch.on).toBe(true);
		setSuggestionsSwitch(false);
		expect(suggestionsSwitch.on).toBe(false);
	});
});

describe('adviceSwitch', () => {
	it('reads its own section and is independent of the suggestions', async () => {
		api.getSection.mockImplementation(async (section) => ({ enabled: section === 'advice' }));
		const user = person();

		await Promise.all([loadAdviceSwitch(user), loadSuggestionsSwitch(user)]);

		expect(api.getSection).toHaveBeenCalledWith('advice');
		expect(adviceSwitch.on).toBe(true);
		expect(suggestionsSwitch.on).toBe(false);
	});

	it('is off for nobody, and follows the form of the switch at once', async () => {
		api.getSection.mockResolvedValue({ enabled: false });
		await loadAdviceSwitch(null);
		expect(adviceSwitch.on).toBe(false);

		await loadAdviceSwitch(person());
		setAdviceSwitch(true);
		expect(adviceSwitch.on).toBe(true);
		setAdviceSwitch(false);
		expect(adviceSwitch.on).toBe(false);
	});
});
