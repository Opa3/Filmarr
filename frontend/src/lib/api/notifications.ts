import { apiRequest } from './client.ts';
import type { ServiceStatus } from './services.ts';
import type { SectionChanges } from './settings.ts';

/**
 * The notifications (backend/src/filmarr/api/v1/notifications.py, docs/benachrichtigungen.md):
 * the channels and their state, test messages, the log of what was sent, the events that can
 * be reported, and the browsers that get Web Push. The channels themselves are settings
 * sections (`/settings/<channel>`).
 */

/** The channels of the page, in its order. */
export const channelNames = ['push', 'email', 'matrix', 'ntfy', 'webhook'] as const;
export type ChannelName = (typeof channelNames)[number];

/** What a channel reports, chosen per channel. */
export const groups = [
	'available',
	'approval',
	'attention',
	'service',
	'error',
	'activity',
	'summary'
] as const;
export type Group = (typeof groups)[number];

/**
 * On for a channel that was never changed. The weekly summary is chosen too: it has a switch of
 * its own, which is off.
 */
export const defaultGroups: readonly Group[] = [
	'available',
	'approval',
	'attention',
	'service',
	'error',
	'summary'
];

export interface Channel {
	/** Also the name of the settings section. */
	name: string;
	enabled: boolean;
	groups: Group[];
	/**
	 * What keeps the channel from sending: names of empty fields, `devices` for Web Push without
	 * a subscribed browser. Worth showing while the channel is switched on.
	 */
	unready: string[];
}

/** Every channel has these fields in its section, besides its own. */
export interface ChannelSettings {
	enabled: boolean;
	groups: Group[];
}

export type DeliveryStatus = 'sent' | 'failed' | 'gone';

export interface Delivery {
	id: number;
	event_id: number;
	event_type: string;
	channel: string;
	/** `admins`, `device:<id>` for a browser, or what a channel of its own calls it. */
	recipient: string;
	/** Name of the browser for `device:<id>`, while it is subscribed. */
	device: string | null;
	title: string;
	status: DeliveryStatus;
	/** Why the last attempt failed. English, as the service or the channel said it. */
	error: string | null;
	attempts: number;
	updated_at: string;
}

export interface Device {
	id: number;
	/** Address at the push service: the same as this browser's subscription, if it is this one. */
	endpoint: string;
	device: string;
	/** Who subscribed it. */
	login: string;
	created_at: string;
	last_success_at: string | null;
	last_error: string | null;
}

export interface PushState {
	/** `applicationServerKey` for `pushManager.subscribe`. */
	public_key: string;
	devices: Device[];
}

/** `PushSubscription.toJSON()` of this browser, plus a name for the list. */
export interface NewDevice {
	endpoint: string;
	keys: { p256dh: string; auth: string };
	device: string;
}

export function listChannels(): Promise<Channel[]> {
	return apiRequest<Channel[]>('/notifications/channels');
}

/** Send a real test message with the values of the form, saved or not. Nothing is saved. */
export async function testChannel(name: string, changes: SectionChanges): Promise<ServiceStatus> {
	const result = await apiRequest<{ ok: boolean; message: string }>(
		`/notifications/channels/${encodeURIComponent(name)}/test`,
		{ method: 'POST', json: changes }
	);
	return { ok: result.ok, message: result.message, version: null, instance_name: null };
}

export function listDeliveries(
	options: { status?: DeliveryStatus; limit?: number; offset?: number } = {}
): Promise<Delivery[]> {
	const query = new URLSearchParams();
	if (options.status) query.set('status', options.status);
	if (options.limit !== undefined) query.set('limit', String(options.limit));
	if (options.offset) query.set('offset', String(options.offset));
	const suffix = query.size > 0 ? `?${query}` : '';
	return apiRequest<Delivery[]>(`/notifications/deliveries${suffix}`);
}

/** Filmarr's public key for Web Push and the subscribed browsers. */
export function getPush(): Promise<PushState> {
	return apiRequest<PushState>('/notifications/push');
}

/** Subscribe this browser. The same browser again replaces its row. */
export function addDevice(device: NewDevice): Promise<Device> {
	return apiRequest<Device>('/notifications/push/devices', { method: 'POST', json: device });
}

/** Unsubscribe the browser with this address (the one asking). Fine if it is unknown. */
export async function removeThisDevice(endpoint: string): Promise<void> {
	await apiRequest<void>('/notifications/push/devices/remove', {
		method: 'POST',
		json: { endpoint }
	});
}

/** Unsubscribe a browser from the list. */
export async function removeDevice(id: number): Promise<void> {
	await apiRequest<void>(`/notifications/push/devices/${id}`, { method: 'DELETE' });
}

/** The weekly summary (`/notifications/summary`); its switch, weekday and time are the section `summary`. */
export interface SummaryPlan {
	enabled: boolean;
	/** When the next one goes out; `null` while it is off. */
	next_at: string | null;
	/** Time zone of the server that weekday and time are meant in (`TZ`). */
	zone: string;
	/** When the last one was handed to the channels. */
	last_at: string | null;
	/** The channels that get it: on, and with the group `summary` in their rules. */
	channels: string[];
	/** The demo world: nothing goes out, "Jetzt eine senden" only shows it. */
	demo: boolean;
}

export interface SummarySent {
	/** Handed to the channels; they deliver it within seconds, the log shows how it went. */
	sent: boolean;
	channels: string[];
	demo: boolean;
	title: string;
	/** The summary as it goes out, in the language of the notifications. */
	text: string;
}

export function getSummaryPlan(): Promise<SummaryPlan> {
	return apiRequest<SummaryPlan>('/notifications/summary');
}

/** Send one now, even if it holds nothing. The schedule stays as it is. */
export function sendSummary(): Promise<SummarySent> {
	return apiRequest<SummarySent>('/notifications/summary/send', { method: 'POST' });
}
