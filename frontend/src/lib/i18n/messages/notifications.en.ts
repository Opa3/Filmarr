import type de from './notifications.de.ts';

const messages: Record<keyof typeof de, string> = {
	'notifications.tab': 'Notifications',

	'notifications.overview.title': 'Channels',
	'notifications.overview.text':
		'Where Filmarr sends messages. A channel sends only once it is switched on and complete.',
	'notifications.overview.loadFailed': 'The channels could not be loaded.',
	'notifications.state.off': 'Off',
	'notifications.state.ready': 'Ready',
	'notifications.state.incomplete': 'Incomplete',
	'notifications.missing': 'Missing: {fields}',
	'notifications.incomplete':
		'Switched on, but incomplete. Nothing arrives over this channel until it is filled in. Missing: {fields}.',
	'notifications.field.url': 'Address',
	'notifications.field.devices': 'a subscribed device',
	'notifications.enabled': 'Use',

	'notifications.language.title': 'Language of the messages',
	'notifications.language.text': 'Applies to every channel.',
	'notifications.language': 'Language',
	'notifications.language.de': 'German',
	'notifications.language.en': 'English',
	'notifications.noAddress':
		'There is no address of Filmarr under “General”. Messages then come without a link; only Web Push opens the page anyway.',
	'notifications.noAddress.link': 'Enter the address',
	'notifications.address': 'Links in the messages lead to {address}.',

	'notifications.push.title': 'Web Push',
	'notifications.push.text':
		'To the browsers and phones subscribed here. Filmarr needs no outside service for it. “Test connection” sends a test message to every device.',
	'notifications.push.short': 'Push',
	'notifications.email.title': 'E-mail',
	'notifications.email.text': 'Through a mail server (SMTP).',
	'notifications.email.short': 'E-mail',
	'notifications.matrix.title': 'Matrix',
	'notifications.matrix.text': 'Into a room, with the account whose access token is entered here.',
	'notifications.matrix.short': 'Matrix',
	'notifications.ntfy.title': 'ntfy',
	'notifications.ntfy.text': 'To a topic on ntfy.sh or an ntfy server of your own.',
	'notifications.ntfy.short': 'ntfy',
	'notifications.webhook.title': 'Webhook',
	'notifications.webhook.text':
		'As JSON to an address you evaluate yourself, or into a Discord channel.',
	'notifications.webhook.short': 'Webhook',

	'notifications.email.host': 'Server',
	'notifications.email.port': 'Port',
	'notifications.email.security': 'Encryption',
	'notifications.email.security.hint': 'STARTTLS for port 587, TLS for port 465.',
	'notifications.email.security.starttls': 'STARTTLS',
	'notifications.email.security.tls': 'TLS',
	'notifications.email.security.none': 'None',
	'notifications.email.username': 'User name',
	'notifications.email.password': 'Password',
	'notifications.email.sender': 'Sender',
	'notifications.email.to': 'Recipients',
	'notifications.email.to.hint': 'Separate several addresses with commas.',

	'notifications.matrix.homeserver': 'Server',
	'notifications.matrix.room': 'Room',
	'notifications.matrix.room.hint':
		'ID (!abc:example.org) or alias (#filmarr:example.org). The account must be in the room.',
	'notifications.matrix.token': 'Access token',
	'notifications.matrix.token.hint': 'Best from an account of its own for Filmarr.',

	'notifications.ntfy.url': 'Server',
	'notifications.ntfy.topic': 'Topic',
	'notifications.ntfy.token': 'Access token',
	'notifications.ntfy.token.hint': 'Only for a protected topic.',

	'notifications.webhook.url': 'Address',
	'notifications.webhook.url.hint':
		'Kept as a secret, because Discord writes its key into the address.',
	'notifications.webhook.format': 'Format',
	'notifications.webhook.format.json': 'JSON of Filmarr',
	'notifications.webhook.format.discord': 'Discord',

	'notifications.push.devices': 'Subscribed devices',
	'notifications.push.devices.empty':
		'No device subscribed yet. Subscribe this browser so that Web Push can deliver something.',
	'notifications.push.unnamed': 'Device without a name',
	'notifications.push.this': 'This browser',
	'notifications.push.thisSubscribed': 'This browser gets Web Push.',
	'notifications.push.subscribe': 'Subscribe this browser',
	'notifications.push.subscribing': 'Subscribing …',
	'notifications.push.unsubscribe': 'Unsubscribe this browser',
	'notifications.push.remove': 'Unsubscribe',
	'notifications.push.removeLabel': 'Unsubscribe {name}',
	'notifications.push.since': 'Subscribed by {login}, {when}',
	'notifications.push.lastSuccess': 'last delivered {when}',
	'notifications.push.unsupported': 'This browser cannot receive push messages.',
	'notifications.push.insecure':
		'Web Push only works over HTTPS. Open Filmarr at its HTTPS address to subscribe this browser.',
	'notifications.push.needsInstall':
		'On iPhone and iPad only the installed app gets push messages: in Safari choose “Share” → “Add to Home Screen”, open Filmarr from there and subscribe here.',
	'notifications.push.deviceName': '{browser} on {system}',
	'notifications.push.denied':
		'Notifications are blocked for Filmarr in this browser. Allow them in the site settings and try again.',
	'notifications.push.noWorker':
		'The service worker of Filmarr is not running. Reload the page and try again.',
	'notifications.push.failed': 'The browser refused: {reason}',

	'notifications.rules.title': 'Rules',
	'notifications.rules.text':
		'What each channel reports. A channel that is switched off sends nothing and keeps its choice.',
	'notifications.rules.group': 'Group',
	'notifications.rules.choose': '{group} over {channel}',
	'notifications.rules.off': 'off',
	'notifications.group.available': 'Available',
	'notifications.group.available.hint': 'A film, a season or new episodes have arrived in Jellyfin',
	'notifications.group.approval': 'Approval',
	'notifications.group.approval.hint': 'A request in Seerr waits for approval',
	'notifications.group.attention': 'Needs attention',
	'notifications.group.attention.hint': 'An import is stuck, a download failed',
	'notifications.group.service': 'Services',
	'notifications.group.service.hint': 'A service went down or is back',
	'notifications.group.error': 'Errors',
	'notifications.group.error.hint': 'A task of Filmarr failed',
	'notifications.group.activity': 'Everyday',
	'notifications.group.activity.hint': 'Request created, download started',

	'notifications.group.summary': 'Weekly summary',
	'notifications.group.summary.hint': 'Once a week, when it is switched on below',

	'notifications.summary.title': 'Weekly summary',
	'notifications.summary.text':
		'One message a week: what arrived in Jellyfin, what has been stuck for more than a week and what waits for a decision, each with the person who requested it. An empty summary is not sent.',
	'notifications.summary.enabled': 'Send the weekly summary',
	'notifications.summary.day': 'Weekday',
	'notifications.summary.day.monday': 'Monday',
	'notifications.summary.day.tuesday': 'Tuesday',
	'notifications.summary.day.wednesday': 'Wednesday',
	'notifications.summary.day.thursday': 'Thursday',
	'notifications.summary.day.friday': 'Friday',
	'notifications.summary.day.saturday': 'Saturday',
	'notifications.summary.day.sunday': 'Sunday',
	'notifications.summary.time': 'Time',
	'notifications.summary.time.hint':
		'For example 08:00, in the time zone of the server. Changing day or time never sends at once.',
	'notifications.summary.next': 'The next one goes out on {date} ({zone}).',
	'notifications.summary.off': 'Switched off. "Send one now" works anyway.',
	'notifications.summary.ways': 'Goes over: {channels}.',
	'notifications.summary.noWay':
		'No channel that is switched on has the weekly summary in its rules, so it arrives nowhere.',
	'notifications.summary.last': 'Last sent: {date}',
	'notifications.summary.send': 'Send one now',
	'notifications.summary.sending': 'Putting it together …',
	'notifications.summary.sent':
		'On its way over {channels}. The log shows in a moment whether it arrived.',
	'notifications.summary.sent.nowhere': 'Not sent: no channel gets it. It would look like this:',
	'notifications.summary.sent.demo': 'Demo: nothing sent. It would look like this:',
	'notifications.summary.demo':
		'Filmarr runs with the demo world. The weekly summary is only shown, never sent.',

	'notifications.log.title': 'Log',
	'notifications.log.text':
		'Every delivery with its outcome, newest first. What did not arrive, Filmarr tries up to five times.',
	'notifications.log.show': 'Show',
	'notifications.log.all': 'All',
	'notifications.log.onlyFailed': 'Failed',
	'notifications.log.empty': 'Nothing sent yet.',
	'notifications.log.emptyFailed': 'Nothing failed.',
	'notifications.log.sent': 'delivered',
	'notifications.log.failed': 'failed',
	'notifications.log.gone': 'device unsubscribed',
	'notifications.log.device': 'to {name}',
	'notifications.log.deviceGone': 'to an unsubscribed device',
	'notifications.log.recipient': 'to {name}',
	'notifications.log.attempts': 'Attempts: {attempts}',
	'notifications.log.more': 'Load older',
	'notifications.log.reload': 'Refresh',

	'job.notify.collect': 'Notifications: read the history',
	'job.notify.send': 'Send a notification',
	'job.notify.summary': 'Weekly summary: check the date'
};

export default messages;
