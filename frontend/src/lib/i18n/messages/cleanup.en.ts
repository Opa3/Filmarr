import type de from './cleanup.de.ts';

const messages: Record<keyof typeof de, string> = {
	'cleanup.nav': 'Clean up',
	'cleanup.title': 'Clean up',
	'cleanup.note': 'Suggestions: {total} · {size} in all',
	'cleanup.hint':
		'Filmarr suggests what nobody has watched for a long time. Only what you confirm one by one is deleted. Seeding torrents keep their space until they are removed.',
	'cleanup.rules':
		'Suggested is what somebody watched, but not for {watched} months; what has been there for {never} months and was never watched; and what takes {size} or more and nobody watched for {large} months. Seasons somebody watched also one by one.',
	'cleanup.rules.noSeasons':
		'Suggested is what somebody watched, but not for {watched} months; what has been there for {never} months and was never watched; and what takes {size} or more and nobody watched for {large} months. Series only as a whole.',
	'cleanup.rules.change': 'Change the rules',
	'cleanup.unwatched': 'Everything not watched lately',
	'cleanup.error': 'The suggestions could not be loaded.',
	'cleanup.more': 'Load more ({shown} of {total})',

	'cleanup.kind': 'Kind',
	'cleanup.kind.all': 'All',
	'cleanup.kind.movie': 'Films',
	'cleanup.kind.series': 'Series',
	'cleanup.rule': 'Reason',
	'cleanup.rule.all': 'All reasons',
	'cleanup.rule.never': 'Never watched',
	'cleanup.rule.long_ago': 'Not watched for long',
	'cleanup.rule.large': 'Big and not watched for a while',
	'cleanup.view': 'Show',
	'cleanup.view.open': 'Suggestions',
	'cleanup.view.passed': 'Passed over ({count})',

	'cleanup.reason.never': 'Added {added} and never watched.',
	'cleanup.reason.longAgo': 'Last watched {when}.',
	'cleanup.reason.longAgoBy': 'Last watched {when}, by {name}.',
	'cleanup.reason.longAgoUnknown':
		'Watched, but Jellyfin does not say when. That counts as long ago.',
	'cleanup.reason.large': 'Takes {size}, last watched {when}.',
	'cleanup.reason.largeBy': 'Takes {size}, last watched {when}, by {name}.',
	'cleanup.reason.largeNever': 'Takes {size}, added {added} and never watched.',
	'cleanup.reason.largeUnknown': 'Takes {size}. Watched, but Jellyfin does not say when.',

	'cleanup.season': 'Season {number}',
	'cleanup.episodes': 'Episodes: {count}',
	'cleanup.requestedBy': 'Requested by {names}',
	'cleanup.sizeUnknown': 'Size unknown',
	'cleanup.passedAt': 'Passed over {when}',
	'cleanup.dismiss': 'Pass over',
	'cleanup.dismiss.hint': 'Does not come back until its size or its watching change.',
	'cleanup.restore': 'Suggest again',
	'cleanup.actionFailed': 'That did not work. Please try again.',

	'cleanup.onlyJellyfin':
		'Only in Jellyfin: {service} has no file of it. It can only be deleted in Jellyfin.',
	'cleanup.openJellyfin': 'Open in Jellyfin',

	'cleanup.delete.open': 'Delete …',
	'cleanup.delete.done': 'Deleted. The list is up to date after the next sync.',
	'cleanup.delete.seasonGone': 'Sonarr no longer has this season.',
	'cleanup.delete.planSeason':
		'Sonarr stops monitoring season {season} of “{name}” and deletes its files from disk ({count}, {size}). The series and its other seasons stay.',

	'cleanup.unknown':
		'Not found in Jellyfin: {count}. Filmarr does not know whether any of it was watched, so it suggests none of it.',

	'cleanup.paused.title': 'Suggestions paused',
	'cleanup.paused.off':
		'“Write down playbacks” is off. Filmarr does not know what has been watched since, so it suggests nothing to delete.',
	'cleanup.paused.stale':
		'What has been watched in Jellyfin could last be read {time}. Filmarr suggests nothing to delete from data that old.',
	'cleanup.paused.never':
		'Filmarr has not read yet what has been watched in Jellyfin. The suggestions come once that works.',
	'cleanup.paused.settings': 'To the settings for playbacks',

	'cleanup.empty.title': 'Nothing to clean up',
	'cleanup.empty.movie': 'No film meets the rules',
	'cleanup.empty.series': 'No series meets the rules',
	'cleanup.empty.noFiles': 'Filmarr knows nothing with a file here yet.',
	'cleanup.empty.checked':
		'With a file and checked: {titles}. Watched in the last {watched} months: {lately}. Never watched, but not there for {never} months yet: {fresh}.',
	'cleanup.empty.hint': 'To clean up sooner, shorten the months under “Change the rules”.',
	'cleanup.none.title': 'No suggestions with these filters',
	'cleanup.none.text': 'Other filters, or none, may bring some.',
	'cleanup.noPassed.title': 'Nothing passed over',
	'cleanup.noPassed.text': 'What you pass over is listed here until something about it changes.',
	'cleanup.reset': 'Reset the filters',

	'cleanup.settings.tab': 'Clean up',
	'cleanup.settings.title': 'Clean up',
	'cleanup.settings.text':
		'When Filmarr suggests deleting a film, a series or a season. Nothing is ever deleted by itself.',
	'cleanup.settings.watchedMonths': 'Watched, but not for this many months',
	'cleanup.settings.watchedMonths.hint':
		'What somebody started or watched, and nobody since for that long.',
	'cleanup.settings.neverMonths': 'Never watched and there for this many months',
	'cleanup.settings.neverMonths.hint':
		'What nobody ever started. What came more recently is not suggested.',
	'cleanup.settings.largeGb': 'Big from (GB)',
	'cleanup.settings.largeGb.hint':
		'What takes at least this much room is suggested sooner (next field).',
	'cleanup.settings.largeMonths': 'Big and not watched for this many months',
	'cleanup.settings.largeMonths.hint':
		'For big titles. Never watched counts only once the title has been there that long.',
	'cleanup.settings.seasons': 'Suggest seasons one by one',
	'cleanup.settings.seasons.hint':
		'Old seasons of a series that stays. Only seasons somebody watched.'
};

export default messages;
