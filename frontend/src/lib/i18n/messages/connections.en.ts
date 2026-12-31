import type de from './connections.de.ts';

/** Settings → Connections. See connections.de.ts. */
const messages: Record<keyof typeof de, string> = {
	'connections.tab': 'Connections',
	'connections.intro':
		'One connection per service. Filmarr checks every connection that is switched on every two minutes and notices by itself when a service fails.',

	'connections.seerr.purpose':
		'Takes the wishes. Filmarr reads requests and reported issues and makes requests for Hermes.',
	'connections.seerr.apiKey': 'The API key is in Seerr under Settings → General → API Key.',
	'connections.radarr.purpose':
		'Finds and downloads the films. Filmarr keeps films, queue and imports in step with Radarr.',
	'connections.radarr.apiKey':
		'The API key is in Radarr under Settings → General → Security → API Key.',
	'connections.sonarr.purpose':
		'Finds and downloads the series. Filmarr keeps series, episodes, queue and imports in step with Sonarr.',
	'connections.sonarr.apiKey':
		'The API key is in Sonarr under Settings → General → Security → API Key.',
	'connections.sabnzbd.purpose':
		'Downloads from Usenet. Filmarr sees what is downloading and helps with downloads that are stuck.',
	'connections.sabnzbd.apiKey':
		'The API key is in SABnzbd under Config → General → Security → API Key (not the NZB key).',
	'connections.qbittorrent.purpose':
		'Downloads torrents. Filmarr sees what is downloading and helps with downloads that are stuck.',
	'connections.qbittorrent.apiKey':
		'From qBittorrent 5.2 on, generate a key under Preferences → WebUI → API Key. Older versions: user and password of the WebUI.',
	'connections.prowlarr.purpose':
		'Manages the indexers. Filmarr sees which indexers are blocked or report errors.',
	'connections.prowlarr.apiKey':
		'The API key is in Prowlarr under Settings → General → Security → API Key.',
	'connections.jellyfin.purpose':
		'Plays. Filmarr reads the library and what was watched, e.g. to see what nobody watched for a long time.',
	'connections.jellyfin.apiKey':
		'In Jellyfin, add a key for Filmarr under Dashboard → Advanced → API Keys.',
	'connections.bazarr.purpose':
		'Fetches subtitles. Filmarr sees which are missing and has Bazarr search again.',
	'connections.bazarr.apiKey':
		'The API key is in Bazarr under Settings → General → Security → API Key.',

	'connections.tdarr.purpose':
		'Converts large files down. Filmarr steers Tdarr for that (Settings → Shrink). Without shrinking Filmarr does not need Tdarr.',
	'connections.tdarr.apiKey':
		'Tdarr 3 asks for a sign-in: create a key in Tdarr under Tools → API Keys. Without sign-in leave it empty.',

	'connections.state.unknown': 'Checking',
	'connections.state.ok': 'Connected',
	'connections.state.down': 'Not reachable',
	'connections.state.authFailed': 'Access refused',
	'connections.state.noAdapter': 'Adapter to come',
	'connections.state.off': 'Switched off',

	'connections.notSet': 'Not set up yet.',
	'connections.setUp': 'Set up',
	'connections.edit': 'Edit',
	'connections.checkNow': 'Check now',
	'connections.checking': 'Checking …',
	'connections.stateLabel': 'State',
	'connections.version': 'Version',
	'connections.versionUnknown': 'not known yet',
	'connections.address': 'Address',
	'connections.checked': 'Checked',
	'connections.notChecked': 'Not checked yet',
	'connections.never': 'never',
	'connections.instance': 'Name in the service',
	'connections.lastError': 'Last error',
	'connections.lastOk': 'Last reachable {when}.',
	'connections.noAdapter.text':
		'This version of Filmarr cannot talk to {name} yet. The connection stays saved and works as soon as the adapter is there.',
	'connections.off.text':
		'Filmarr neither checks nor uses this connection. Address, credentials and webhook are kept.',
	'connections.disable': 'Switch off',
	'connections.enable': 'Switch on',
	'connections.delete': 'Delete',
	'connections.deleteConfirm': 'Delete for good',
	'connections.deleteHint':
		'Filmarr forgets the address, the credentials and the webhook secret. Switching off keeps everything.',
	'connections.keep': 'Keep',
	'connections.exists': 'There is a connection to this service already. Please reload the page.',

	'connections.dialog.new': 'Set up {name}',
	'connections.dialog.edit': 'Edit {name}',
	'connections.field.name': 'Name',
	'connections.field.name.hint': 'Empty: {label}.',
	'connections.field.baseUrl': 'Address',
	'connections.field.baseUrl.hint':
		'How Filmarr reaches the service, for example {example}. In the same Docker network the name of the container works.',
	'connections.field.publicUrl': 'Address for links',
	'connections.field.publicUrl.hint':
		'Where links from Filmarr lead when the service has another address in the browser. Empty: the address above.',
	'connections.field.apiKey': 'API key',
	'connections.field.username': 'User name',
	'connections.field.password': 'Password',
	'connections.field.login.hint':
		'Only needed without an API key: the login of the WebUI. Without either, the address of Filmarr has to be on qBittorrent’s list of addresses that skip the login.',
	'connections.field.categories': 'Categories',
	'connections.field.categories.hint':
		'The categories for films and series, separated by commas. Filmarr leaves all others alone. Empty: the categories Radarr and Sonarr have entered for this client.',
	'connections.create': 'Add',
	'connections.cancel': 'Cancel',
	'connections.error.apiKey': 'Please enter the API key.',
	'connections.error.username': 'A password needs a user name.',
	'connections.test.noAdapter':
		'Adapter to come: this version of Filmarr cannot talk to {name} yet. Saving works anyway.',

	'connections.webhook.title': 'Webhook',
	'connections.webhook.text':
		'{name} tells Filmarr about changes at once, instead of Filmarr finding them at the next sync.',
	'connections.webhook.lastReceived': 'Last received {when}',
	'connections.webhook.never': 'None received yet',
	'connections.webhook.address': 'Address of Filmarr for {name}',
	'connections.webhook.address.hint':
		'The address at which {name} reaches Filmarr. In the same Docker network e.g. http://filmarr:8586.',
	'connections.webhook.url': 'Webhook address',
	'connections.webhook.header': 'Header Authorization',
	'connections.webhook.username': 'User name (HTTP Basic)',
	'connections.webhook.password': 'Password (HTTP Basic)',
	'connections.webhook.install': 'Enter in {name}',
	'connections.webhook.installing': 'Entering …',
	'connections.webhook.installed': 'Entered. {name} reports to Filmarr from now on.',
	'connections.webhook.installFailed': 'Not entered',
	'connections.webhook.hint.manager':
		'{name} calls the address once to test it and refuses when Filmarr does not answer there. An earlier entry "Filmarr" is replaced.',
	'connections.webhook.hint.seerr':
		'Seerr has only one webhook. If it calls another address already, Filmarr asks before replacing it.',
	'connections.webhook.inUse': 'Seerr’s webhook calls another address already.',
	'connections.webhook.replace': 'Replace anyway',
	'connections.webhook.manual.manager':
		'By hand: in {name} under Settings → Connect → Webhook, method POST, with user name and password from above.',
	'connections.webhook.manual.jellyfin':
		'In Jellyfin’s webhook plugin, add a "Generic Destination" with this address and enter the header Authorization with the value above under "Headers". Then tick "Item Added", "Playback Start" and "Playback Stop" as well as "Movies" and "Episodes", tick "Send All Properties (ignores template)", and save.',
	'connections.webhook.renew': 'New secret',
	'connections.webhook.renewConfirm': 'Yes, new secret',
	'connections.webhook.renewHint':
		'The old one stops working at once. Enter the webhook in the service again afterwards.',
	'connections.webhook.secretError': 'The secret no longer fits Filmarr’s key. A new one helps.',

	'connections.summary.title': 'Services',
	'connections.audioarr.title': 'AudioARR',
	'connections.audioarr.text':
		'The sister app for audiobooks. Filmarr only reads from it, with its API key: for the shared overview and for the audiobook that belongs to a film. Without this connection Filmarr works as before.',
	'connections.audioarr.url': 'Address',
	'connections.audioarr.url.hint':
		'How Filmarr reaches AudioARR, for example http://audioarr:8585 in the same Docker network.',
	'connections.audioarr.apiKey': 'API key',
	'connections.audioarr.apiKey.hint':
		"AudioARR's API key, under Settings → Sign-in in AudioARR. Read only: Filmarr changes nothing there.",
	'connections.audioarr.publicUrl': 'Public address',
	'connections.audioarr.publicUrl.hint':
		'How you open AudioARR in the browser. Links from Filmarr lead there. Empty: the address above.',

	'connections.summary.text': 'State of the connections, checked every two minutes.',
	'connections.summary.manage': 'Manage connections',
	'connections.summary.empty': 'No connections yet.',

	'job.connections.check': 'Check services'
};

export default messages;
