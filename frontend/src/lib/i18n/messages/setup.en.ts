import type de from './setup.de.ts';

const messages: Record<keyof typeof de, string> = {
	'setup.title': 'Set up Filmarr',
	'setup.close': 'Close the assistant',
	'setup.open': 'Open the setup assistant',
	'setup.offer': 'Rather step by step?',
	'setup.steps.label': 'Steps of the setup',
	'setup.progress': 'Step {step} of {total}',
	'setup.back': 'Back',
	'setup.next': 'Next',
	'setup.skip': 'Skip',
	'setup.start': 'Let’s go',
	'setup.finish': 'To the overview',
	'setup.mark.done': 'set up',
	'setup.mark.failing': 'not reachable',
	'setup.mark.some': 'partly set up',

	'setup.step.welcome': 'Welcome',
	'setup.step.seerr': 'Seerr',
	'setup.step.radarr': 'Radarr',
	'setup.step.sonarr': 'Sonarr',
	'setup.step.jellyfin': 'Jellyfin',
	'setup.step.downloads': 'Download clients',
	'setup.step.prowlarr': 'Prowlarr',
	'setup.step.bazarr': 'Bazarr',
	'setup.step.hermes': 'Hermes: access',
	'setup.step.skill': 'Hermes: skill',
	'setup.step.reports': 'Hermes: reports',
	'setup.step.done': 'Done',

	'setup.welcome.title': 'Welcome to Filmarr',
	'setup.welcome.text':
		'Filmarr connects to your services for films and series and to Hermes. The assistant goes through them one after the other. Skip what you do not use or want to set up later.',
	'setup.welcome.need': 'What you need',
	'setup.welcome.address':
		'The address of each service, as Filmarr reaches it. In the same Docker network the name of the container will do, e.g. http://radarr:7878.',
	'setup.welcome.apiKey':
		'The API key of each service. The assistant says where to find it with each service.',
	'setup.welcome.hermes': 'For Hermes: access to its config.yaml and its folder of skills.',
	'setup.welcome.safe': 'What Filmarr changes in your services',
	'setup.welcome.safe.text':
		'Only what a button says, such as "Enter in Radarr" for the webhook. "Test connection" and "Add" only ask the service and change nothing there.',
	'setup.welcome.later':
		'You can close the assistant at any time. Open it again under Settings → Connections.',

	'setup.seerr.title': 'Connect Seerr',
	'setup.seerr.text':
		'Requests land in Seerr, also those of Hermes. Once created, "Enter in Seerr" enters Filmarr’s webhook, and Seerr reports new requests at once.',
	'setup.radarr.title': 'Connect Radarr',
	'setup.radarr.text':
		'Radarr searches and downloads the films. Once created, "Enter in Radarr" enters Filmarr’s webhook, and Radarr reports downloads and imports at once.',
	'setup.sonarr.title': 'Connect Sonarr',
	'setup.sonarr.text':
		'Sonarr searches and downloads the series. Once created, "Enter in Sonarr" enters Filmarr’s webhook, and Sonarr reports downloads and imports at once.',
	'setup.jellyfin.title': 'Connect Jellyfin',
	'setup.jellyfin.text':
		'Jellyfin plays. Filmarr reads the library and playbacks without a plugin too, just a little later. With the webhook plugin Jellyfin reports new titles and playbacks at once.',
	'setup.downloads.title': 'Connect the download clients',
	'setup.downloads.text':
		'SABnzbd downloads from Usenet, qBittorrent downloads torrents. Set up what you use. Filmarr only looks after the categories for films and series.',
	'setup.prowlarr.title': 'Connect Prowlarr',
	'setup.prowlarr.text':
		'Without Prowlarr, Filmarr only misses the view of the indexers: which are blocked or report errors.',
	'setup.bazarr.title': 'Connect Bazarr',
	'setup.bazarr.text':
		'Without Bazarr, only the subtitles are missing: which are missing, and the search for them.',

	'setup.jellyfin.plugin.title': 'Webhook plugin in Jellyfin (optional)',
	'setup.jellyfin.plugin.text':
		'Without the plugin, Filmarr asks Jellyfin at regular intervals. With it, Jellyfin reports at once.',
	'setup.jellyfin.plugin.1':
		'In Jellyfin, install the plugin "Webhook" under Dashboard → Plugins → Catalog and restart Jellyfin.',
	'setup.jellyfin.plugin.2': 'In the settings of the plugin, choose "Add Generic Destination".',
	'setup.jellyfin.plugin.3':
		'Enter the webhook address from above as "Webhook Url". Under "Headers", add an entry with the key Authorization and the value of the header from above.',
	'setup.jellyfin.plugin.4':
		'Tick the events "Item Added", "Playback Start" and "Playback Stop", and the types "Movies" and "Episodes" (and "Series" if new series should be reported).',
	'setup.jellyfin.plugin.5': 'Tick "Send All Properties (ignores template)" and save.',

	'setup.hermes.title': 'Give Hermes access',
	'setup.hermes.text':
		'Hermes searches and requests through Filmarr. Switch on the tools, choose the Seerr account for its requests and create a token. The finished entry for Hermes’s config.yaml is there to copy.',
	'setup.skill.title': 'Put the skill into Hermes',
	'setup.skill.text':
		'The skill tells Hermes when to ask Filmarr and when AudioARR, to ask before every request, and how to handle the reports.',
	'setup.skill.file': 'Skill {version}',
	'setup.skill.fileUnknown': 'Skill',
	'setup.skill.fileText': 'The version that belongs to this version of Filmarr.',
	'setup.skill.download': 'Download SKILL.md',
	'setup.skill.path': 'Place on the computer of Hermes',
	'setup.skill.steps': 'How to',
	'setup.skill.step.1': 'Download SKILL.md.',
	'setup.skill.step.2':
		'Put it on the computer of Hermes under the path below. Replace an older version there.',
	'setup.skill.step.3': 'Send /reset to Hermes in Matrix. Then it knows the skill.',
	'setup.skill.content': 'Show the content',
	'setup.skill.contentLabel': 'SKILL.md',
	'setup.reports.title': 'Reports to Hermes',
	'setup.reports.text':
		'Filmarr tells Hermes by itself when a title has arrived or something is stuck. For that, Hermes gets a route for Filmarr, and Filmarr the address of that route.',

	'setup.done.title': 'Done',
	'setup.done.text':
		'Filmarr now syncs with the connected services. The first sync takes a few minutes, then the overview, requests and films & series fill up.',
	'setup.done.services': 'Services',
	'setup.done.notSet': 'Not set up',
	'setup.done.change': 'Change',
	'setup.done.hermes': 'Hermes',
	'setup.done.tools': 'Tools for the agent',
	'setup.done.token': 'Token',
	'setup.done.reports': 'Reports',
	'setup.done.on': 'On',
	'setup.done.off': 'Off',
	'setup.done.tokenSet': 'Created',
	'setup.done.tokenMissing': 'Missing',
	'setup.done.again': 'You can open the assistant again at any time under Settings → Connections.'
};

export default messages;
