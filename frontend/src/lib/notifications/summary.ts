import type { Channel } from '#lib/api/notifications.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import type { SectionDef } from '#lib/settings/form.ts';

/*
 * The weekly summary (backend/src/filmarr/core/notifications/summary.py): the settings section
 * `summary` as a form, and the words around it. It goes over every channel that is on and has
 * the group `summary` in its rules.
 */

export const weekdays = [
	'monday',
	'tuesday',
	'wednesday',
	'thursday',
	'friday',
	'saturday',
	'sunday'
] as const;

export const summaryForm: SectionDef = {
	section: 'summary',
	title: 'notifications.summary.title',
	description: 'notifications.summary.text',
	fields: [
		{ name: 'enabled', kind: 'toggle', label: 'notifications.summary.enabled' },
		{
			name: 'day',
			kind: 'select',
			label: 'notifications.summary.day',
			options: weekdays.map((day) => ({
				value: day,
				label: `notifications.summary.day.${day}` as MessageKey
			}))
		},
		{
			name: 'time',
			kind: 'text',
			label: 'notifications.summary.time',
			help: 'notifications.summary.time.hint',
			placeholder: '08:00'
		}
	]
};

/** The channels that get the summary, in the order of the page. */
export function summaryChannels(channels: readonly Channel[]): Channel[] {
	return channels.filter((channel) => channel.enabled && channel.groups.includes('summary'));
}

/**
 * A moment as the server's clock shows it: "Montag, 14. Dezember, 08:00". Falls back to the
 * browser's zone if the browser does not know the server's.
 */
export function atServer(iso: string, zone: string, locale: string): string {
	const options: Intl.DateTimeFormatOptions = {
		weekday: 'long',
		day: 'numeric',
		month: 'long',
		hour: '2-digit',
		minute: '2-digit'
	};
	try {
		return new Intl.DateTimeFormat(locale, { ...options, timeZone: zone }).format(new Date(iso));
	} catch {
		return new Intl.DateTimeFormat(locale, options).format(new Date(iso));
	}
}
