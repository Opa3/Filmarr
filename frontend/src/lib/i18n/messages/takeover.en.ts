import type de from './takeover.de.ts';

/** Take over settings from AudioARR (docs/einstellungen-teilen.md). See takeover.de.ts. */
const messages: Record<keyof typeof de, string> = {
	'takeover.title': 'Take over settings from AudioARR',
	'takeover.description':
		'What both apps need is entered once: AI access, notification channels and download services. Keys and passwords are not shown here, only transferred. Switches, limits, categories and folders stay as they are.',
	'takeover.failed': "AudioARR's settings could not be fetched.",
	'takeover.again': 'Ask again',

	'takeover.group.ai': 'AI',
	'takeover.group.ai.text':
		'Provider, keys, models and fallback providers. The limits stay per app.',
	'takeover.group.channels': 'Notifications',
	'takeover.group.channels.text':
		'Addresses and logins of ntfy, Matrix, e-mail and webhook. Whether a channel is on and what it reports stays here.',
	'takeover.group.downloads': 'Download services',
	'takeover.group.downloads.text':
		'Address and login of Prowlarr, SABnzbd and qBittorrent as connections. Categories stay here.',

	'takeover.section.ai': 'AI',
	'takeover.section.email': 'E-mail',
	'takeover.section.ntfy': 'ntfy',
	'takeover.section.matrix': 'Matrix',
	'takeover.section.webhook': 'Webhook',
	'takeover.section.prowlarr': 'Prowlarr',
	'takeover.section.sabnzbd': 'SABnzbd',
	'takeover.section.qbittorrent': 'qBittorrent',

	'takeover.status.new': 'new',
	'takeover.status.same': 'same',
	'takeover.status.different': 'different',
	'takeover.here': 'here',

	'takeover.nothing': 'Nothing is entered for this in AudioARR.',
	'takeover.summary': '{fresh} new, {different} different',
	'takeover.overwrite': 'Also overwrite the {count} different values that are already here',
	'takeover.apply': 'Take over',
	'takeover.working': 'Taking over …',
	'takeover.done': '{count} fields taken over.',
	'takeover.error': '{section} was not taken over: {reason}',

	'takeover.state.not_set_up':
		'The connection to AudioARR is not set up yet. Enter its address and API key above.',
	'takeover.state.unreachable': 'AudioARR does not answer. Is it running, is the address right?',
	'takeover.state.refused': 'AudioARR does not accept the API key.',
	'takeover.state.outdated': 'This version of AudioARR cannot do that yet. A newer version can.',
	'takeover.state.invalid':
		'AudioARR answered with something Filmarr does not understand. Is the address that of AudioARR?',
	'takeover.state.off':
		'AudioARR does not hand out its settings. In AudioARR, under Settings → Connections in the box "Filmarr", switch on "Hand out settings to Filmarr".',

	'connections.audioarr.share': 'Hand out settings to AudioARR',
	'connections.audioarr.share.hint':
		'Lets AudioARR fetch the AI access, notification channels and download services from here, so you enter them once. The values leave Filmarr in plain text, but only to AudioARR with its API key. Off: nothing is handed out.',

	'connections.audioarr.audiobooks': 'Include listened audiobooks in suggestions',
	'connections.audioarr.audiobooks.hint':
		'The suggestions of films and series (page "Suggestions") also go by the audiobooks the person listened to in AudioARR. The person needs their login among their accounts under People. The titles go to the AI without names. Off: only the history from Jellyfin counts.'
};

export default messages;
