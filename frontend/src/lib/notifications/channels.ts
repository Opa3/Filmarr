import { testChannel, type ChannelName } from '#lib/api/notifications.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import type { FieldDef, SectionDef } from '#lib/settings/form.ts';

/*
 * The sections of the notifications as forms (backend/src/filmarr/core/settings/sections/
 * notifications.py). Every channel has the switch "Verwenden" and "Verbindung testen", which
 * sends a real test message with the values of the form. The groups of a channel are chosen in
 * the card of the rules below the channels, not in its form.
 */

const enabled: FieldDef = { name: 'enabled', kind: 'toggle', label: 'notifications.enabled' };

/** Values the channels return that the form does not edit. */
const ignore = ['groups'];

function channel(name: ChannelName, fields: FieldDef[]): SectionDef {
	return {
		section: name,
		title: `notifications.${name}.title` as MessageKey,
		description: `notifications.${name}.text` as MessageKey,
		fields: [enabled, ...fields],
		ignore,
		test: (changes) => testChannel(name, changes)
	};
}

/** Language of every message, on every channel. */
export const language: SectionDef = {
	section: 'notifications',
	title: 'notifications.language.title',
	description: 'notifications.language.text',
	fields: [
		{
			name: 'language',
			kind: 'select',
			label: 'notifications.language',
			options: [
				{ value: 'de', label: 'notifications.language.de' },
				{ value: 'en', label: 'notifications.language.en' }
			]
		}
	]
};

/** Web Push: no fields of its own, the devices are listed below the switch. */
export const push = channel('push', []);

export const email = channel('email', [
	{
		name: 'host',
		kind: 'text',
		label: 'notifications.email.host',
		placeholder: 'mail.example.org'
	},
	{ name: 'port', kind: 'number', label: 'notifications.email.port', min: 1, max: 65535 },
	{
		name: 'security',
		kind: 'select',
		label: 'notifications.email.security',
		help: 'notifications.email.security.hint',
		options: [
			{ value: 'starttls', label: 'notifications.email.security.starttls' },
			{ value: 'tls', label: 'notifications.email.security.tls' },
			{ value: 'none', label: 'notifications.email.security.none' }
		]
	},
	{ name: 'username', kind: 'text', label: 'notifications.email.username' },
	{
		name: 'password',
		kind: 'secret',
		label: 'notifications.email.password',
		sentTo: ['host', 'port', 'security']
	},
	{
		name: 'sender',
		kind: 'text',
		label: 'notifications.email.sender',
		placeholder: 'filmarr@example.org'
	},
	{
		name: 'to',
		kind: 'text',
		label: 'notifications.email.to',
		help: 'notifications.email.to.hint',
		placeholder: 'admin@example.org'
	}
]);

export const matrix = channel('matrix', [
	{
		name: 'homeserver_url',
		kind: 'url',
		label: 'notifications.matrix.homeserver',
		placeholder: 'https://matrix.example.org'
	},
	{
		name: 'room',
		kind: 'text',
		label: 'notifications.matrix.room',
		help: 'notifications.matrix.room.hint',
		placeholder: '#filmarr:example.org'
	},
	{
		name: 'access_token',
		kind: 'secret',
		label: 'notifications.matrix.token',
		help: 'notifications.matrix.token.hint',
		sentTo: ['homeserver_url']
	}
]);

export const ntfy = channel('ntfy', [
	{
		name: 'url',
		kind: 'url',
		label: 'notifications.ntfy.url',
		placeholder: 'https://ntfy.sh'
	},
	{ name: 'topic', kind: 'text', label: 'notifications.ntfy.topic' },
	{
		name: 'token',
		kind: 'secret',
		label: 'notifications.ntfy.token',
		help: 'notifications.ntfy.token.hint',
		sentTo: ['url']
	}
]);

export const webhook = channel('webhook', [
	{
		name: 'url',
		kind: 'secret',
		label: 'notifications.webhook.url',
		help: 'notifications.webhook.url.hint'
	},
	{
		name: 'format',
		kind: 'select',
		label: 'notifications.webhook.format',
		options: [
			{ value: 'json', label: 'notifications.webhook.format.json' },
			{ value: 'discord', label: 'notifications.webhook.format.discord' }
		]
	}
]);

/** The forms of the channels, in the order of the page. */
export const channelForms: Record<ChannelName, SectionDef> = { push, email, matrix, ntfy, webhook };

/** Names of the fields `unready` can name, to say which of them is empty. */
export const fieldLabels: Record<string, MessageKey> = {
	host: 'notifications.email.host',
	sender: 'notifications.email.sender',
	to: 'notifications.email.to',
	homeserver_url: 'notifications.matrix.homeserver',
	room: 'notifications.matrix.room',
	access_token: 'notifications.matrix.token',
	url: 'notifications.field.url',
	topic: 'notifications.ntfy.topic',
	devices: 'notifications.field.devices'
};
