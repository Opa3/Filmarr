import type de from './unwatched.de.ts';

const messages: Record<keyof typeof de, string> = {
	'playback.tabs.label': 'Views of playbacks',
	'playback.tabs.history': 'History',
	'playback.tabs.unwatched': 'Not watched lately',

	'unwatched.note': 'Matches: {total} · {size} in all',
	'unwatched.hint': 'Only a list for cleaning up: nothing is deleted here.',
	'unwatched.error': 'The list could not be loaded.',
	'unwatched.more': 'Load more ({shown} of {total})',

	'unwatched.idle': 'Not watched for',
	'unwatched.added': 'Added longer ago than',
	'unwatched.span.count': 'Number',
	'unwatched.span.any': 'any',
	'unwatched.unit': 'Unit',
	'unwatched.unit.d': 'days',
	'unwatched.unit.w': 'weeks',
	'unwatched.unit.m': 'months',
	'unwatched.never': 'Never watched',
	'unwatched.person': 'Person',
	'unwatched.person.all': 'Everyone',
	'unwatched.person.hint':
		'With a person, only what they watched counts; with “Everyone”, every playback counts.',
	'unwatched.kind': 'Kind',
	'unwatched.kind.all': 'All',
	'unwatched.kind.movie': 'Films',
	'unwatched.kind.series': 'Series',
	'unwatched.size': 'At least (GB)',
	'unwatched.requested': 'Requested by',
	'unwatched.requested.any': 'Anyone',
	'unwatched.seasons': 'Seasons one by one',
	'unwatched.sort': 'Sort by',
	'unwatched.sort.size': 'Size',
	'unwatched.sort.watched': 'Last watched',
	'unwatched.sort.added': 'Added',
	'unwatched.reset': 'Reset filters',

	'unwatched.season': 'Season {number}',
	'unwatched.episodes': 'Episodes: {count}',
	'unwatched.sizeUnknown': 'Size unknown',
	'unwatched.onlyJellyfin': 'Only in Jellyfin',
	'unwatched.lastWatched': 'Last watched {when}',
	'unwatched.lastWatchedBy': 'Last watched {when} by {name}',
	'unwatched.watchedUnknown': 'Watched, time unknown',
	'unwatched.watchedUnknownBy': 'Watched by {name}, time unknown',
	'unwatched.neverWatched': 'Never watched',
	'unwatched.notInJellyfin': 'Not found in Jellyfin, so unknown whether watched',
	'unwatched.addedAt': 'Added {when}',
	'unwatched.requestedBy': 'Requested by {names}',

	'unwatched.none.title': 'Nothing found',
	'unwatched.none.text': 'No film and no series matches these filters.',
	'unwatched.empty.title': 'Nothing on disk yet',
	'unwatched.empty.text':
		'Once Radarr and Sonarr are synced, this shows what takes how much room and when it was watched last.'
};

export default messages;
