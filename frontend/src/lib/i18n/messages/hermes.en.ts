import type de from './hermes.de.ts';

const messages: Record<keyof typeof de, string> = {
	'hermes.tab': 'Hermes',

	'hermes.settings.title': 'Hermes Agent',
	'hermes.settings.text':
		'The chat agent searches films and series through Filmarr and requests them in Seerr. Audiobooks stay with AudioARR.',
	'hermes.enabled': 'Provide tools for the agent',
	'hermes.enabled.hint': 'Off: Filmarr answers "not found" at /mcp, and Hermes sees no tools.',
	'hermes.language': 'Language of the answers',
	'hermes.language.hint':
		'Filmarr writes the sentences Hermes passes on in this language, and searches Seerr in it.',
	'hermes.language.de': 'German',
	'hermes.language.en': 'English',
	'hermes.interventions': 'Interventions',
	'hermes.decisions': 'Allow interventions through the agent',
	'hermes.decisions.hint':
		'On: Hermes reports interventions with their options, sees the tools for them and acts only once someone explicitly chose an option in the chat. When asked, Hermes then cancels any open request, not only its own. Off: Hermes only says that something needs a decision in Filmarr.',
	'hermes.deletions': 'Allow deleting through the agent',
	'hermes.deletions.hint':
		'On: Hermes can delete films and series from Radarr or Sonarr, with their files if asked, and only after asking and getting a yes in the chat. Off: deleting only on the title page in Filmarr.',
	'hermes.people.heading': 'People',
	'hermes.people': 'Tell people apart',
	'hermes.people.hint':
		"Off: every message to Hermes counts as yours, and requests go to the Seerr account below. On: Hermes says with every call who wrote, and Filmarr requests under that person's own Seerr account. Who may do what is under Settings → People. Add yourself there first, with your name in the chat and “Everything”.",
	'hermes.warn.noToken': 'No token yet: Hermes only gets in once one is created below.',
	'hermes.warn.noAccount': 'No Seerr account chosen yet: Hermes can search, but not request.',

	'hermes.account.title': 'Seerr account for requests',
	'hermes.account.text':
		'Requests made through Hermes are made for this account and approved right away. With “Tell people apart” only those of admins without a Seerr account of their own.',
	'hermes.account.label': 'Account',
	'hermes.account.none': 'No account (Hermes requests nothing)',
	'hermes.account.admin': 'Admin',
	'hermes.account.mayNotRequest': 'may not request',
	'hermes.account.gone': 'Account {id} (no longer in Seerr)',
	'hermes.account.hint':
		'Hermes only cancels requests of this account, also ones made directly in Seerr. With “Tell people apart” also the person’s own.',
	'hermes.account.cannotRequest':
		'This account may not request in Seerr. Seerr would refuse every request from Hermes.',
	'hermes.account.noConnection':
		'Seerr is not connected in Filmarr yet, or switched off. Set up the connection to Seerr first, then choose the account here.',
	'hermes.account.connections': 'Go to connections',
	'hermes.account.error': 'Seerr did not return its people: {message}',

	'hermes.setup.title': 'Enter in Hermes',
	'hermes.setup.text': 'Hermes adds Filmarr as an MCP server, next to AudioARR.',
	'hermes.setup.address': 'Address for Hermes',
	'hermes.setup.addressHint':
		'If this is not the address Hermes reaches Filmarr at, enter the address of Filmarr on the General tab.',

	'hermes.token.set': 'A token is stored. Filmarr only keeps its hash and cannot show it again.',
	'hermes.token.none': 'No token yet. Without one, Hermes does not get in.',
	'hermes.token.create': 'Create token',
	'hermes.token.replace': 'Create new token',
	'hermes.token.replaceConfirm': 'Replace old token',
	'hermes.token.replaceHint': 'The old token stops working at once. Hermes needs the new one.',
	'hermes.token.delete': 'Delete token',
	'hermes.token.deleteConfirm': 'Delete token for good',
	'hermes.token.deleteHint': 'Hermes no longer gets in afterwards.',
	'hermes.token.keep': 'Keep',
	'hermes.token.created': 'New token. Copy it now, it will not be shown again:',

	'hermes.snippet.title': 'Entry in ~/.hermes/config.yaml',
	'hermes.snippet.withToken': 'The new token is already in it.',
	'hermes.snippet.placeholder': 'Put the token in place of <TOKEN>.',

	'hermes.steps.title': 'How it works',
	'hermes.steps.1': 'Switch on "Provide tools for the agent" above and choose the Seerr account.',
	'hermes.steps.2':
		'In Seerr, switch off CSRF protection under Settings, Network. Otherwise Seerr refuses every request.',
	'hermes.steps.3': 'Create a token and copy the entry while the token is shown.',
	'hermes.steps.4':
		'Add the entry to ~/.hermes/config.yaml under mcp_servers. If audioarr is already there, filmarr goes next to it.',
	'hermes.steps.5':
		'Send /reload-mcp in Hermes or restart Hermes. The tools are then called mcp_filmarr_….',
	'hermes.steps.6':
		'Put the skill from docs/hermes/SKILL.md at ~/.hermes/skills/media/filmarr/SKILL.md and send /reset in Hermes.',

	'hermes.tools.title': 'Tools',
	'hermes.tools.text': 'What Hermes can do through Filmarr.',
	'hermes.tools.readOnly': 'read only',
	'hermes.tools.changes': 'changes something',
	'hermes.tools.destructive': 'removes something',
	'hermes.tools.switch.decisions': 'only with "Allow interventions"',
	'hermes.tools.switch.deletions': 'only with "Allow deleting"',
	'hermes.tool.search_media':
		'Searches films and series and says whether they are there, requested or can be requested.',
	'hermes.tool.request_media':
		'Requests a film, a series or single seasons for the chosen account, without approval.',
	'hermes.tool.cancel_request':
		'Cancels a request of the chosen account and stops Radarr or Sonarr from searching on.',
	'hermes.tool.service_status': 'Says whether every connected service can be reached.',
	'hermes.tool.list_requests':
		'Lists the requests with where they stand: open, with a problem or all.',
	'hermes.tool.get_status':
		'Tells where a film or series stands, with seasons and download. Filmarr then reports what becomes of it.',
	'hermes.tool.queue': 'Shows what is downloading, how far it is and what is stuck.',
	'hermes.tool.whats_new': 'Tells what arrived in Jellyfin in the last days.',
	'hermes.tool.whats_coming':
		'Tells what comes out soon: episodes and films that Radarr and Sonarr monitor.',
	'hermes.tool.search_subtitles':
		'Has Bazarr search missing subtitles: for a film, a series, a season, an episode or only one language.',
	'hermes.tool.list_decisions': 'Lists the open interventions with their sentence and options.',
	'hermes.tool.get_decision':
		'Shows one intervention with its reason, the words of the service and the options.',
	'hermes.tool.decide_request': 'Approves or declines a request once someone said so in the chat.',
	'hermes.tool.find_releases': 'Has Radarr or Sonarr search for releases now and lists the hits.',
	'hermes.tool.grab_release':
		'Loads the chosen hit. A download of the title in the queue is removed, its data deleted and its release blocked first.',
	'hermes.tool.manual_import':
		'Imports the files of a finished download by hand, as a preview first if asked.',
	'hermes.tool.retry':
		'Tries again: look at the import, search anew, hand the request on again, search subtitles, check a service.',
	'hermes.tool.remove_download':
		'Removes the download of an intervention with its files in the download client.',
	'hermes.tool.scan_library': 'Has Jellyfin scan its libraries again.',
	'hermes.tool.answer_report':
		'Answers a problem somebody reported in Seerr, in the words from the chat.',
	'hermes.tool.resolve_report': 'Marks a reported problem in Seerr as resolved.',
	'hermes.tool.put_off_decision': 'Puts an intervention off for some hours.',
	'hermes.tool.pause_downloads':
		'Pauses the downloads of films and series in SABnzbd and qBittorrent.',
	'hermes.tool.resume_downloads': 'Resumes the paused downloads of films and series.',
	'hermes.tool.delete_title':
		'Deletes a film or series from Radarr or Sonarr, with its files if asked, only after asking.',

	'hermes.reports.title': 'Reports to Hermes',
	'hermes.reports.text':
		'Filmarr tells Hermes by itself what becomes of the titles: a film or a season is in Jellyfin, new episodes are there, a request was declined, a download failed or a service is down. Hermes posts the message in the chat.',
	'hermes.reports.enabled': 'Send reports',
	'hermes.reports.enabled.hint':
		'Off: Filmarr sends Hermes nothing by itself. The tools work all the same.',
	'hermes.reports.url': 'Webhook of the agent',
	'hermes.reports.url.hint':
		'The route in Hermes, as Filmarr reaches Hermes. The name at the end is the name of the route.',
	'hermes.reports.all': 'Report every request',
	'hermes.reports.all.hint':
		'Off: only what Hermes requested itself or was asked about. On: every request in Seerr, also those of other people.',
	'hermes.reports.test': 'Test report',
	'hermes.reports.warn.noUrl': 'No webhook yet: Filmarr does not know where to send.',
	'hermes.reports.warn.noSecret':
		'No secret yet: create one below and enter it in the route in Hermes.',

	'hermes.route.title': 'Route in Hermes',
	'hermes.route.text':
		'Hermes takes reports only when they are signed. Filmarr signs with the secret of the route.',
	'hermes.route.snippet': 'Route in ~/.hermes/config.yaml',
	'hermes.route.withSecret': 'The new secret is filled in already.',
	'hermes.route.placeholder': 'Put the secret in place of <SECRET>.',
	'hermes.route.steps.1': 'Create a secret and copy the route while the secret is shown.',
	'hermes.route.steps.2':
		'Paste the route into ~/.hermes/config.yaml. If Hermes has the webhook platform already (for AudioARR, say), only add the block filmarr under routes.',
	'hermes.route.steps.3': 'Restart Hermes. The messages go to the room in MATRIX_HOME_ROOM.',
	'hermes.route.steps.4':
		'Above, enter the address of the route as the webhook, e.g. http://hermes:8644/webhooks/filmarr, switch on "Send reports" and save.',
	'hermes.route.steps.5': '"Test report": the test message must arrive in the chat.',

	'hermes.secret.set': 'A secret is stored, encrypted. Filmarr does not show it again.',
	'hermes.secret.none': 'No secret yet. Without one Filmarr sends no reports.',
	'hermes.secret.create': 'Create secret',
	'hermes.secret.replace': 'Create new secret',
	'hermes.secret.replaceConfirm': 'Replace the old secret',
	'hermes.secret.replaceHint':
		'Hermes then refuses every report until the route has the new secret.',
	'hermes.secret.keep': 'Keep',
	'hermes.secret.created': 'New secret. Copy it now, it is not shown again:'
};

export default messages;
