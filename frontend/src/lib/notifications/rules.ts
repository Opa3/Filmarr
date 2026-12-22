import {
	groups,
	type Channel,
	type Delivery,
	type DeliveryStatus,
	type Group
} from '#lib/api/notifications.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

/*
 * The rules (which channel reports which group) and the words of the page, kept apart from the
 * components so they can be tested on their own.
 */

/** The groups each channel reports, by channel name. */
export type Rules = Record<string, Group[]>;

export function rulesOf(channels: readonly Channel[]): Rules {
	return Object.fromEntries(channels.map((channel) => [channel.name, inOrder(channel.groups)]));
}

/** The groups in the order of the page (and of the backend). */
export function inOrder(chosen: Iterable<Group>): Group[] {
	const set = new Set(chosen);
	return groups.filter((group) => set.has(group));
}

export function toggled(rules: Rules, channel: string, group: Group): Rules {
	const chosen = new Set(rules[channel] ?? []);
	if (chosen.has(group)) chosen.delete(group);
	else chosen.add(group);
	return { ...rules, [channel]: inOrder(chosen) };
}

/** The channels whose groups differ from the saved ones, with their new groups. */
export function changedRules(saved: Rules, current: Rules): [string, Group[]][] {
	return Object.entries(current).filter(
		([channel, chosen]) => inOrder(saved[channel] ?? []).join() !== inOrder(chosen).join()
	);
}

/** How a channel stands, as a tag: off, ready, or on but missing something. */
export type ChannelState = 'off' | 'ready' | 'incomplete';

export function channelState(channel: Channel): ChannelState {
	if (!channel.enabled) return 'off';
	return channel.unready.length > 0 ? 'incomplete' : 'ready';
}

export const channelStateTone: Record<ChannelState, Tone> = {
	off: 'muted',
	ready: 'ok',
	incomplete: 'warn'
};

export const channelStateLabel: Record<ChannelState, MessageKey> = {
	off: 'notifications.state.off',
	ready: 'notifications.state.ready',
	incomplete: 'notifications.state.incomplete'
};

export const groupLabel: Record<Group, MessageKey> = {
	available: 'notifications.group.available',
	approval: 'notifications.group.approval',
	attention: 'notifications.group.attention',
	service: 'notifications.group.service',
	error: 'notifications.group.error',
	activity: 'notifications.group.activity',
	summary: 'notifications.group.summary'
};

export const groupHint: Record<Group, MessageKey> = {
	available: 'notifications.group.available.hint',
	approval: 'notifications.group.approval.hint',
	attention: 'notifications.group.attention.hint',
	service: 'notifications.group.service.hint',
	error: 'notifications.group.error.hint',
	activity: 'notifications.group.activity.hint',
	summary: 'notifications.group.summary.hint'
};

export const deliveryTone: Record<DeliveryStatus, Tone> = {
	sent: 'ok',
	failed: 'danger',
	gone: 'muted'
};

export const deliveryLabel: Record<DeliveryStatus, MessageKey> = {
	sent: 'notifications.log.sent',
	failed: 'notifications.log.failed',
	gone: 'notifications.log.gone'
};

/** Short name of a channel, for the heads of the rules and the log. */
export function channelLabel(name: string): MessageKey | null {
	const known: Record<string, MessageKey> = {
		push: 'notifications.push.short',
		email: 'notifications.email.short',
		matrix: 'notifications.matrix.short',
		ntfy: 'notifications.ntfy.short',
		webhook: 'notifications.webhook.short'
	};
	return known[name] ?? null;
}

/**
 * Who got a message, in words: the name of a browser, "a browser" once it is gone, or what a
 * channel of its own calls its recipient. `null` for the admins, which says nothing more than
 * the channel.
 */
export function recipientOf(delivery: Delivery): { key: MessageKey; name?: string } | null {
	if (delivery.recipient === 'admins') return null;
	if (delivery.recipient.startsWith('device:')) {
		return delivery.device
			? { key: 'notifications.log.device', name: delivery.device }
			: { key: 'notifications.log.deviceGone' };
	}
	return { key: 'notifications.log.recipient', name: delivery.recipient };
}
