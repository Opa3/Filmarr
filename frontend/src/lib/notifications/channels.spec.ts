import { describe, expect, it } from 'vitest';
import { channelNames } from '#lib/api/notifications.ts';
import { hasMessage } from '#lib/i18n/translate.ts';
import { channelForms, fieldLabels, language } from './channels.ts';

describe('channelForms', () => {
	it('has a form with switch and test for every channel', () => {
		for (const name of channelNames) {
			const form = channelForms[name];
			expect(form.section).toBe(name);
			expect(form.fields[0]).toEqual({
				name: 'enabled',
				kind: 'toggle',
				label: 'notifications.enabled'
			});
			expect(form.test).toBeTypeOf('function');
			expect(form.ignore).toContain('groups');
		}
	});

	it('only names texts that exist', () => {
		for (const form of [language, ...Object.values(channelForms)]) {
			const keys = [form.title, form.description, ...form.fields.flatMap(fieldKeys)];
			for (const key of keys) if (key) expect(hasMessage(key), key).toBe(true);
		}
		for (const key of Object.values(fieldLabels)) expect(hasMessage(key), key).toBe(true);
	});

	it('keeps the address of a webhook secret', () => {
		expect(channelForms.webhook.fields.find((field) => field.name === 'url')?.kind).toBe('secret');
	});
});

function fieldKeys(field: (typeof language.fields)[number]): (string | undefined)[] {
	return [field.label, field.help, ...(field.options ?? []).map((option) => option.label)];
}
