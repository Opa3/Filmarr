import type { Channel } from '#lib/api/notifications.ts';
import { describe, expect, it } from 'vitest';
import { atServer, summaryChannels, summaryForm, weekdays } from './summary.ts';

function channel(name: string, overrides: Partial<Channel> = {}): Channel {
	return { name, enabled: true, groups: ['summary'], unready: [], ...overrides };
}

describe('weekly summary', () => {
	it('goes over the channels that are on and have it in their rules', () => {
		const found = summaryChannels([
			channel('push'),
			channel('email', { enabled: false }),
			channel('ntfy', { groups: ['service'] }),
			channel('webhook')
		]);
		expect(found.map((entry) => entry.name)).toEqual(['push', 'webhook']);
	});

	it('shows the next date on the clock of the server', () => {
		const iso = '2026-12-14T07:00:00Z';
		expect(atServer(iso, 'Europe/Berlin', 'de')).toBe('Montag, 14. Dezember um 08:00');
		expect(atServer(iso, 'America/New_York', 'en')).toBe('Monday, December 14 at 02:00 AM');
		expect(atServer(iso, 'Not/AZone', 'de')).toContain('14. Dezember');
	});

	it('offers every weekday', () => {
		const day = summaryForm.fields.find((field) => field.name === 'day');
		expect(day?.options?.map((option) => option.value)).toEqual([...weekdays]);
	});
});
