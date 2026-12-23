/** Interventions: what waits for a person, and deciding about it (FP-14). */
const messages = {
	'interventions.nav': 'Interventions',
	'interventions.title': 'Interventions',
	'interventions.badge': '{count} open',
	'interventions.count': 'Open: {open} · put off: {snoozed}',
	'interventions.show': 'Show',
	'interventions.show.open': 'Open',
	'interventions.show.snoozed': 'Put off',
	'interventions.show.closed': 'Done',
	'interventions.detect': 'Check now',
	'interventions.detect.help': 'Filmarr looks right away instead of waiting for the next round.',
	'interventions.detecting': 'Checking …',
	'interventions.error': 'The interventions could not be loaded.',
	'interventions.more': 'Show more ({shown} of {total})',
	'interventions.empty.title': 'Nothing waits for you',
	'interventions.empty.text':
		'As soon as something cannot go on without you, it shows up here: with the reason in one sentence and what you can do.',
	'interventions.empty.snoozed': 'Nothing is put off.',
	'interventions.empty.closed': 'Nothing done yet.',

	'interventions.kind.import_blocked': 'Import stuck',
	'interventions.kind.download_failed': 'Download failed',
	'interventions.kind.stalled': 'Download stalled',
	'interventions.kind.not_found': 'Nothing found',
	'interventions.kind.approval': 'Request waiting',
	'interventions.kind.request_failed': 'Request failed',
	'interventions.kind.not_in_jellyfin': 'Not in Jellyfin',
	'interventions.kind.subtitles_missing': 'Subtitles missing',
	'interventions.kind.report': 'Problem reported',
	'interventions.kind.service': 'Service trouble',

	'interventions.state.snoozed': 'Put off until {time}',
	'interventions.state.resolved': 'Done {time}',
	'interventions.state.dismissed': 'Left alone',
	'interventions.since': 'began {time}',
	'interventions.working': '“{option}” is running, the services are on it.',
	'interventions.scan.label': 'Progress of the Jellyfin scan',
	'interventions.scan.starting': 'Jellyfin takes the scan on.',
	'interventions.scan.running': 'Jellyfin is scanning its libraries.',
	'interventions.scan.reading': 'The scan is over. Filmarr reads what it brought.',
	'interventions.scan.missing': 'The scan finished {time}, Jellyfin still lacks the title.',
	'interventions.scan.stopped': 'The scan was stopped or failed {time}.',
	'interventions.decidedBy': 'chosen by {person}',
	'interventions.lastError': '“{option}” did not go through: {error}',

	'interventions.option.import': 'Import anyway',
	'interventions.option.retry_import': 'Try the import again',
	'interventions.option.other_release': 'Choose another release',
	'interventions.option.blocklist_search': 'Block and search again',
	'interventions.option.remove': 'Remove the download',
	'interventions.option.wait': 'Wait an hour',
	'interventions.option.search': 'Search again',
	'interventions.option.replace_file': 'Delete and search again',
	'interventions.option.pick_release': 'See the hits',
	'interventions.option.approve': 'Approve',
	'interventions.option.decline': 'Decline',
	'interventions.option.retry_request': 'Hand the request over again',
	'interventions.option.scan_library': 'Have Jellyfin scan',
	'interventions.option.search_subtitles': 'Search subtitles again',
	'interventions.option.pick_subtitles': 'Choose subtitles',
	'interventions.option.resolve_issue': 'Mark as resolved',
	'interventions.option.comment': 'Answer',
	'interventions.option.check_service': 'Check the connection',
	'interventions.option.test_indexer': 'Test the indexer',

	'interventions.hint.import':
		'Imports the files of the finished download, even though Radarr or Sonarr have doubts.',
	'interventions.hint.retry_import': 'Radarr or Sonarr look at the finished downloads again now.',
	'interventions.hint.other_release':
		'Shows the hits of the search. A download of the title that still runs is removed, its data deleted and its release blocked first.',
	'interventions.hint.blocklist_search':
		'Removes the download and its data, blocks its release and lets Radarr or Sonarr search for another.',
	'interventions.hint.remove':
		'Takes the download out of the queue and the download client, nothing else.',
	'interventions.hint.wait': 'Puts the intervention off for an hour.',
	'interventions.hint.search': 'Radarr or Sonarr search once more now.',
	'interventions.hint.replace_file':
		'Deletes the file, blocks its release and has Radarr or Sonarr search another. You see what is deleted first.',
	'interventions.hint.pick_release':
		'Shows every hit, rejected ones too, with the reason. You can load one anyway.',
	'interventions.hint.approve': 'Seerr approves the request and hands it on.',
	'interventions.hint.decline': 'Seerr declines the request; the reason goes into the history.',
	'interventions.hint.retry_request': 'Seerr hands the request to Radarr or Sonarr once more.',
	'interventions.hint.scan_library': 'Jellyfin looks through its libraries for new files.',
	'interventions.hint.search_subtitles': 'Bazarr searches the missing subtitles once more.',
	'interventions.hint.pick_subtitles':
		'Shows what the providers have for the film. You load one of them.',
	'interventions.hint.resolve_issue': 'Sets the report to resolved in Seerr.',
	'interventions.hint.comment': 'Writes an answer under the report in Seerr.',
	'interventions.hint.check_service': 'Filmarr asks the service again now.',
	'interventions.hint.test_indexer':
		'Prowlarr tests the indexer. If it works, the block is lifted.',

	'interventions.more.label': 'More options for “{name}”',
	'interventions.snooze.day': 'Show again tomorrow',
	'interventions.snooze.week': 'Show again in a week',
	'interventions.dismiss': 'Leave it while it stays so',
	'interventions.reopen': 'Open again',
	'interventions.cancel': 'Cancel',
	'interventions.close': 'Close',
	'interventions.loading': 'Asking …',

	'interventions.confirm.remove': 'The download “{release}” is removed and its data deleted.',
	'interventions.confirm.removeAny': 'The download is removed and its data deleted.',
	'interventions.confirm.removeNow': 'Remove now',
	'interventions.confirm.blocklist_search':
		'The download “{release}” is removed, its data deleted and its release blocked. Then {service} searches for another.',
	'interventions.confirm.blocklistAny':
		'The download is removed, its data deleted and its release blocked. Then another one is searched for.',
	'interventions.confirm.blocklistNow': 'Block and search again',

	'interventions.decline.reason': 'Reason (kept in Filmarr’s history)',
	'interventions.decline.placeholder': 'For example: we have it already',
	'interventions.decline.now': 'Decline now',

	'interventions.comment.label': 'Answer (shown in Seerr)',
	'interventions.comment.placeholder': 'For example: it is being loaded again',
	'interventions.comment.now': 'Send answer',

	'interventions.releases.title': 'Hits of the search',
	'interventions.releases.searching': 'Asking the indexers, this takes a moment …',
	'interventions.releases.none': 'The search found nothing.',
	'interventions.releases.replaces':
		'Removed with their data and blocked first: {releases}. Only then does the chosen release load.',
	'interventions.releases.replacesNothing': 'No download of the title runs, nothing is replaced.',
	'interventions.releases.season': 'Season',
	'interventions.releases.seasonNumber': 'Season {number}',
	'interventions.releases.grab': 'Load this one',
	'interventions.releases.grabTitle': 'Load “{release}”',
	'interventions.releases.approved': 'would be taken',
	'interventions.releases.rejected': 'rejected',
	'interventions.releases.blocked': 'cannot be loaded',
	'interventions.releases.peers': '{seeders} seeders',
	'interventions.releases.age': '{hours} h old',
	'interventions.releases.ageDays': '{days} days old',
	'interventions.releases.score': 'Score {score}',
	'interventions.releases.all': 'Show all {count}',
	'interventions.releases.fewer': 'Show fewer',
	'interventions.releases.searchAgain': 'Search again',

	'interventions.import.title': 'This is imported',
	'interventions.import.none': 'No file can be imported.',
	'interventions.import.as': 'as {target}',
	'interventions.import.skipped': 'stays where it is',
	'interventions.import.replaces': 'Replaces the existing file ({file}), even if it is better.',
	'interventions.import.replace': 'Replace and import',
	'interventions.import.run': 'Import these files',

	'interventions.replace.file': 'Will be deleted',
	'interventions.replace.fileUnnamed': 'The file that is there',
	'interventions.replace.noFile': 'Nothing, there is no file any more.',
	'interventions.replace.release': 'Will be blocked',
	'interventions.replace.alreadyBlocked': 'Is on the blocklist already.',
	'interventions.replace.unknownRelease':
		'Nothing: {service} no longer knows which release the file came from. It might load the same one again.',
	'interventions.replace.text':
		'{service} then searches another release. Until it is there, the title is missing in Jellyfin.',
	'interventions.replace.textEpisodes':
		'{service} then searches another release. Until it is there, these episodes are missing in Jellyfin.',
	'interventions.replace.textNoFile': '{service} searches another release now.',
	'interventions.replace.now': 'Delete the file and search again',
	'interventions.replace.searchNow': 'Search now',

	'interventions.subtitles.title': 'Subtitles of the providers',
	'interventions.subtitles.searching': 'Asking the providers, this takes a moment …',
	'interventions.subtitles.none': 'The providers have nothing.',
	'interventions.subtitles.take': 'Load this one',
	'interventions.subtitles.score': 'Score {score}%',

	'interventions.done.ok': 'Done: {option}',
	'interventions.done.notOk': '“{option}” ran, but with bad news: {message}',

	'interventions.failure.unknown_problem': 'This intervention no longer exists.',
	'interventions.failure.closed': 'This intervention is already done.',
	'interventions.failure.not_offered': 'This option is no longer offered here.',
	'interventions.failure.invalid': 'A choice or a detail is missing for this.',
	'interventions.failure.expired': 'The list of hits has expired. Please search again.',
	'interventions.failure.changed': 'There is another file by now. Look again, nothing was deleted.',
	'interventions.failure.not_allowed': 'The service does not load this hit at all.',
	'interventions.failure.no_connection': 'No connection to this service is set up.',
	'interventions.failure.gone':
		'The service no longer has it; the intervention will close by itself shortly.',
	'interventions.failure.nothing_to_import': 'The download holds no file that can be imported.',
	'interventions.failure.refused': 'The service says no: {message}',
	'interventions.failure.decided': 'The request no longer waits, someone has decided it already.',
	'interventions.failure.csrf':
		'Seerr allows no change from outside while its CSRF protection is on. Turn it off in Seerr under Settings, Network, or decide there.',
	'interventions.failure.auth':
		'The service does not let Filmarr in. Check the API key in the connections.',
	'interventions.failure.unreachable': 'The service cannot be reached right now.',
	'interventions.failure.removed':
		'The old download is removed with its data and blocked, but the new release did not arrive. Choose another one or search again.',
	'interventions.failure.fileDeleted':
		'The file is deleted, but the rest did not go through. Try again to start the search.',
	'interventions.failure.other': 'That did not go through. Try again in a moment.',

	'interventions.failure.confirm_required': 'Removing downloads has to be confirmed.',

	'interventions.filter.label': 'Filter',
	'interventions.filter.kind': 'Kind',
	'interventions.filter.allKinds': 'All kinds',
	'interventions.filter.unmatched': 'Only unknown downloads',
	'interventions.filter.unmatched.help':
		'Downloads that Radarr or Sonarr cannot match to a film or series, for example because they come from another app.',
	'interventions.filter.reset': 'Clear filter',
	'interventions.empty.filtered': 'Nothing waits with this filter. Clear it to see everything.',

	'interventions.select.all': 'Select all shown',
	'interventions.select.everything': 'Select all {total}',
	'interventions.select.loading': 'Loading …',
	'interventions.select.one': 'Select “{name}”',

	'interventions.bulk.region': 'Edit the selection',
	'interventions.bulk.selected': 'Selected: {count}',
	'interventions.bulk.clear': 'Clear selection',
	'interventions.bulk.stop': 'Stop',
	'interventions.bulk.running': '“{action}” is running: {handled} of {total}',
	'interventions.bulk.confirm.remove':
		'These downloads are removed from Radarr or Sonarr and from the download client, their data deleted. Affected: {count}.',
	'interventions.bulk.confirm.blocklist_search':
		'These downloads are removed, their data deleted and their releases blocked, then Radarr and Sonarr each search for another. Affected: {count}.',
	'interventions.bulk.confirm.others': 'and more: {count}',
	'interventions.bulk.confirm.unmatched':
		'Among them downloads without a title: {count}. Radarr and Sonarr cannot match them to a film or series, they may be downloads of another app, such as audiobooks of AudioARR. I have checked: none of them belongs to another app.',
	'interventions.bulk.confirm.now': 'Run now: {action} ({count})',
	'interventions.bulk.report': 'Done: “{action}” went through for {done}.',
	'interventions.bulk.notOk': 'With bad news: {names}',
	'interventions.bulk.failed': 'Not done: {count}. They stay selected.',

	'interventions.event.problem.opened': 'Intervention needed',
	'interventions.event.problem.reopened': 'Intervention open again',
	'interventions.event.problem.resolved': 'Intervention done, the cause is gone',
	'interventions.event.problem.snoozed': 'Intervention put off',
	'interventions.event.problem.dismissed': 'Intervention left alone',
	'interventions.event.problem.healed': 'Stuck download replaced',
	'interventions.event.action.import_started': 'Import started by hand',
	'interventions.event.action.import_retried': 'Import tried again',
	'interventions.event.action.release_grabbed': 'Release chosen by hand',
	'interventions.event.action.download_removed': 'Download removed',
	'interventions.event.action.search_started': 'Search started',
	'interventions.event.action.file_replaced': 'File deleted, searching another release',
	'interventions.event.action.file_replaced.failed':
		'File deleted, searching another release failed',
	'interventions.event.action.release_unblocked': 'Release unblocked',
	'interventions.event.action.library_scanned': 'Jellyfin scans the library',
	'interventions.event.action.subtitles_searched': 'Subtitles searched again',
	'interventions.event.action.subtitle_downloaded': 'Subtitle loaded by hand',
	'interventions.event.action.indexer_tested': 'Indexer tested',
	'interventions.event.action.issue_commented': 'Answered a reported problem',
	'interventions.event.action.issue_resolved': 'Reported problem marked as resolved',
	'interventions.event.action.request_retried': 'Request handed over again',
	'interventions.event.action.request_approved': 'Request approved',
	'interventions.event.action.request_declined': 'Request declined',
	'interventions.event.action.title_deleted': 'Removed from {service}, the files stayed',
	'interventions.event.action.title_deleted.files': 'Deleted from {service}, with the files',
	'interventions.event.action.seasons_deleted':
		'Season {seasons} deleted with its files, Sonarr no longer monitors it',
	'interventions.event.action.seasons_deleted.failed':
		'Season {seasons} no longer monitored, deleting the files failed',

	'interventions.block.title': 'Intervention needed',
	'interventions.block.all': 'All interventions ({count})',
	'interventions.block.more': 'and {count} more',

	'interventions.settings.title': 'Interventions',
	'interventions.settings.text': 'When Filmarr reports something as an intervention.',
	'interventions.settings.tab': 'Interventions',
	'interventions.settings.stalled': 'Download stalled for (minutes)',
	'interventions.settings.stalled.hint':
		'A download without data or without progress becomes an intervention after this time.',
	'interventions.settings.notFound': 'Nothing found after (hours)',
	'interventions.settings.notFound.hint':
		'An approved request without a release becomes an intervention after this time.',
	'interventions.settings.notInJellyfin': 'Not in Jellyfin after (minutes)',
	'interventions.settings.notInJellyfin.hint':
		'An imported title that Jellyfin does not show becomes an intervention after this time.',
	'interventions.subtitles.open': 'The titles concerned on the page “Subtitles”',
	'interventions.settings.subtitles': 'Subtitles missing for (hours)',
	'interventions.settings.subtitles.hint':
		'If Bazarr finds no subtitles for this long, it becomes one intervention for all titles concerned. 0: never.',
	'interventions.settings.disk': 'At least free (GB)',
	'interventions.settings.disk.hint':
		'A root folder of Radarr or Sonarr with less space becomes an intervention. 0: never.',
	'interventions.settings.heal.heading': 'Stuck downloads',
	'interventions.settings.heal': 'Replace stuck downloads by itself',
	'interventions.settings.heal.hint':
		'When a download stands for too long, Filmarr removes it with its data, blocks the release and lets Radarr or Sonarr search for another one. You get a message. Off until you switch it on.',
	'interventions.settings.healAfter': 'Replace after (hours)',
	'interventions.settings.healAfter.hint':
		'How long a download has to stand without progress, counted from the intervention "Download stalled". After a download client was out of reach, the time starts again.',

	'job.problems.detect': 'Find interventions',
	'job.problems.services': 'Interventions: ask the services',
	'job.problems.scan': 'Follow the scan of Jellyfin',
	'job.problems.reports': 'Read the reported problems from Seerr'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
