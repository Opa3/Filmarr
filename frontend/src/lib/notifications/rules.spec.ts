import { describe, expect, it } from 'vitest';
import type { Channel, Delivery } from '#lib/api/notifications.ts';
import { groups } from '#lib/api/notifications.ts';
import { hasMessage } from '#lib/i18n/translate.ts';
import {
	changedRules,
	channelLabel,
	channelState,
	groupHint,
	groupLabel,
	inOrder,
	recipientOf,
	rulesOf,
	toggled
} from './rules.ts';

function channel(name: string, overrides: Partial<Channel> = {}): Channel {
	return { name, enabled: false, groups: ['service', 'error'], unready: [], ...overrides };
}

function delivery(overrides: Partial<Delivery>): Delivery {
	return {
		id: 1,
		event_id: 1,
		event_type: 'connection.down',
		channel: 'push',
		recipient: 'admins',
		device: null,
		title: 'Dienst ausgefallen',
		status: 'sent',
		error: null,
		attempts: 1,
		updated_at: '2026-12-10T12:00:00Z',
		...overrides
	};
}

describe('rules', () => {
	it('keeps the groups in the order of the page', () => {
		expect(inOrder(['activity', 'available', 'error'])).toEqual(['available', 'error', 'activity']);
	});

	it('switches one group of one channel', () => {
		const rules = rulesOf([channel('email'), channel('ntfy')]);

		const on = toggled(rules, 'email', 'available');
		const off = toggled(on, 'email', 'error');

		expect(on.email).toEqual(['available', 'service', 'error']);
		expect(off.email).toEqual(['available', 'service']);
		expect(off.ntfy).toEqual(['service', 'error']);
		expect(rules.email).toEqual(['service', 'error']);
	});

	it('finds the channels to save', () => {
		const saved = rulesOf([channel('email'), channel('ntfy')]);
		const back = toggled(toggled(saved, 'ntfy', 'activity'), 'ntfy', 'activity');
		const changed = toggled(back, 'email', 'activity');

		expect(changedRules(saved, back)).toEqual([]);
		expect(changedRules(saved, changed)).toEqual([['email', ['service', 'error', 'activity']]]);
	});
});

describe('channelState', () => {
	it('says off, ready or what is missing', () => {
		expect(channelState(channel('email', { unready: ['host'] }))).toBe('off');
		expect(channelState(channel('email', { enabled: true }))).toBe('ready');
		expect(channelState(channel('push', { enabled: true, unready: ['devices'] }))).toBe(
			'incomplete'
		);
	});
});

describe('recipientOf', () => {
	it('names browsers, gone browsers and own recipients', () => {
		expect(recipientOf(delivery({}))).toBeNull();
		expect(recipientOf(delivery({ recipient: 'device:3', device: 'Firefox auf Linux' }))).toEqual({
			key: 'notifications.log.device',
			name: 'Firefox auf Linux'
		});
		expect(recipientOf(delivery({ recipient: 'device:3', status: 'gone' }))).toEqual({
			key: 'notifications.log.deviceGone'
		});
		expect(recipientOf(delivery({ channel: 'hermes', recipient: 'hermes' }))).toEqual({
			key: 'notifications.log.recipient',
			name: 'hermes'
		});
	});
});

describe('words', () => {
	it('has a name and a hint for every group', () => {
		for (const group of groups) {
			expect(hasMessage(groupLabel[group])).toBe(true);
			expect(hasMessage(groupHint[group])).toBe(true);
		}
	});

	it('names the channels it knows and leaves others alone', () => {
		expect(channelLabel('push')).toBe('notifications.push.short');
		expect(channelLabel('hermes')).toBeNull();
	});
});
