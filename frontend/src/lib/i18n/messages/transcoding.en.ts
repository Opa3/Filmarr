import type de from './transcoding.de.ts';

const messages: Record<keyof typeof de, string> = {
	'transcoding.nav': 'Shrink',
	'transcoding.tab': 'Shrink',
	'transcoding.title': 'Shrink',
	'transcoding.intro': 'Tdarr converts everything above {resolution}p down.',
	'transcoding.settingsLink': 'Settings',
	'transcoding.off.title': 'Shrinking is switched off',
	'transcoding.off.text':
		'Switch it on under Settings → Shrink. Filmarr needs a connection to Tdarr first.',
	'transcoding.off.action': 'Open the settings',
	'transcoding.scan': 'Read the files again',
	'transcoding.scanning': 'Reading …',
	'transcoding.checked': 'Last checked {when}.',

	'transcoding.state.title': 'State',
	'transcoding.state.running': 'Tdarr is converting.',
	'transcoding.waiting.no_tdarr': 'Tdarr is not connected.',
	'transcoding.waiting.unreachable': 'A service cannot be reached.',
	'transcoding.waiting.credentials': 'The stored credentials of a service cannot be read.',
	'transcoding.waiting.streaming': 'Someone is watching. It goes on once nobody watches.',
	'transcoding.waiting.jellyfin':
		'Filmarr cannot see whether someone is watching: Jellyfin is not connected or does not answer.',
	'transcoding.waiting.window': 'The files you already have wait for the time window.',
	'transcoding.waiting.seeding': 'The other files wait until their torrents have seeded enough.',
	'transcoding.waiting.no_qbittorrent':
		'Files from torrents are waiting: qBittorrent is not connected.',
	'transcoding.waiting.auto_accept':
		'“Auto accept successful transcodes” is on in Tdarr. Switch it off, or Tdarr replaces the original before Filmarr has checked.',
	'transcoding.waiting.tdarr_paused': 'Tdarr is paused.',
	'transcoding.waiting.manual': 'No automatic is on: Filmarr only converts what you pick.',
	'transcoding.waiting.nothing': 'Nothing to convert right now.',
	'transcoding.waiting.connections': 'Open the connections',

	'transcoding.summary.open': 'Still open',
	'transcoding.summary.openValue': '{count} ({size})',
	'transcoding.summary.saved': 'Space saved',
	'transcoding.summary.done': 'Converted',
	'transcoding.summary.excluded': 'Excluded',

	'transcoding.active.title': 'Running now',
	'transcoding.active.eta': 'Time left {eta}',
	'transcoding.active.encoder': 'Encoder: {encoder}',

	'transcoding.list.title': 'Files',
	'transcoding.group': 'Which files',
	'transcoding.group.open': 'Open',
	'transcoding.group.done': 'Done',
	'transcoding.group.left': 'Left out',
	'transcoding.empty.reading': 'Filmarr is still reading the files of Radarr and Sonarr.',
	'transcoding.empty.open': 'No file is larger than {resolution}p.',
	'transcoding.empty.rest': 'Nothing is open besides what runs right now.',
	'transcoding.empty.done': 'Nothing has been converted yet.',
	'transcoding.empty.left': 'No file was left out or has failed.',
	'transcoding.more': 'Load more',

	'transcoding.item.waiting': 'Waiting',
	'transcoding.item.seeding': 'Still seeding',
	'transcoding.item.running': 'Running',
	'transcoding.item.replacing': 'Replacing',
	'transcoding.item.done': 'Converted',
	'transcoding.item.skipped': 'Left as it is',
	'transcoding.item.failed': 'Failed',
	'transcoding.item.excluded': 'Excluded',
	'transcoding.item.requested': 'Next up',
	'transcoding.item.saved': '{size} saved',
	'transcoding.item.until': 'The torrent seeds until {when}.',

	'transcoding.reason.streaming': 'Stopped because someone is watching. Starts over later.',
	'transcoding.reason.connection_off': 'The connection is switched off.',
	'transcoding.reason.excluded': 'Stopped because the title is excluded.',
	'transcoding.reason.switched_off': 'Stopped because shrinking was switched off.',
	'transcoding.reason.queued': 'Queued in Tdarr.',
	'transcoding.reason.held': 'Converted. The original is replaced as soon as nobody is watching.',
	'transcoding.reason.manager': 'Waiting for Radarr or Sonarr.',
	'transcoding.reason.seeding': 'The torrent has to seed longer.',
	'transcoding.reason.no_qbittorrent': 'qBittorrent is not connected, so the seed time is unknown.',
	'transcoding.reason.small_enough': 'Already small enough.',
	'transcoding.reason.dolby_vision':
		'Dolby Vision without HDR10: converting would get the colours wrong.',
	'transcoding.reason.no_video': 'There is no video in the file.',
	'transcoding.reason.bigger': 'The new file would be larger than the original.',
	'transcoding.reason.not_found': 'Tdarr cannot find the file. Are the paths right?',
	'transcoding.reason.outside_root': 'The file is not in a media folder.',
	'transcoding.reason.tdarr_error': 'Tdarr reports an error.',
	'transcoding.reason.cancelled': 'Cancelled in Tdarr.',
	'transcoding.reason.no_encoder': 'No encoder worked.',
	'transcoding.reason.no_result': 'Tdarr gave no result.',
	'transcoding.reason.duration': 'The new file had another length than the original.',
	'transcoding.reason.too_large': 'The new file was still too large.',
	'transcoding.reason.too_small': 'The new file came out too small.',
	'transcoding.reason.codec': 'The new file did not have the chosen video format.',
	'transcoding.reason.audio_lost': 'Audio tracks were missing from the new file.',
	'transcoding.reason.hdr': 'HDR was not converted.',
	'transcoding.reason.replace': 'The original could not be replaced.',
	'transcoding.reason.manager_failed': 'Radarr or Sonarr did not answer.',

	'transcoding.action.convert': 'Convert now',
	'transcoding.action.retry': 'Try again',
	'transcoding.action.convert.hint':
		'As soon as nobody is watching. The time window and seed time do not count.',
	'transcoding.action.exclude': 'Never convert',
	'transcoding.action.include': 'Allow converting again',
	'transcoding.action.failed': 'That did not work.',
	'transcoding.error.disabled': 'Shrinking is switched off.',
	'transcoding.error.unreachable': 'A service could not be asked: {reason}',

	'transcoding.card.title': 'Shrink',
	'transcoding.card.text': 'Files of this title above the target resolution.',
	'transcoding.card.none': 'No file is larger than the target resolution.',
	'transcoding.card.excluded': 'This title is never converted.',
	'transcoding.card.convert': 'Convert all now',
	'transcoding.card.all': 'See all files',

	'transcoding.settings.title': 'Shrink',
	'transcoding.settings.text':
		'Convert large films and series down with Tdarr to save space. The original is deleted only after the new file has been checked. Add Tdarr under Connections first.',
	'transcoding.settings.enabled': 'Switch shrinking on',
	'transcoding.settings.enabled.hint':
		'On: Filmarr converts what you pick on a title page or under “Shrink”. It only starts by itself once you switch an automatic on below, so you can try a few films first.',
	'transcoding.settings.automatic': 'Automatic',
	'transcoding.settings.automaticNew': 'Convert new downloads by itself',
	'transcoding.settings.automaticNew.hint':
		'What arrives from now on: Usenet right after the import, torrents after the seed time.',
	'transcoding.settings.automaticExisting': 'Convert the files you already have by itself',
	'transcoding.settings.automaticExisting.hint':
		'Everything that is there already, the largest first. Best switched on once the first results look good.',
	'transcoding.settings.movies': 'The automatic converts films',
	'transcoding.settings.series': 'The automatic converts series',
	'transcoding.settings.format': 'Target format',
	'transcoding.settings.resolution': 'Highest resolution',
	'transcoding.settings.resolution.hint':
		'Anything larger is converted down to this. Radarr and Sonarr do not download the title larger again afterwards.',
	'transcoding.resolution.720': '720p (HD)',
	'transcoding.resolution.1080': '1080p (Full HD)',
	'transcoding.settings.videoCodec': 'Video',
	'transcoding.settings.videoCodec.hint':
		'Every browser plays H.264. H.265 is smaller, but some devices need it converted while playing.',
	'transcoding.codec.h264': 'H.264 (plays everywhere)',
	'transcoding.codec.h265': 'H.265 (smaller)',
	'transcoding.settings.audio': 'Audio',
	'transcoding.settings.audio.hint':
		'Every browser plays AAC. Unchanged: the audio tracks stay as they are.',
	'transcoding.audio.aac': 'Convert to AAC',
	'transcoding.audio.copy': 'Leave unchanged',
	'transcoding.settings.container': 'File format',
	'transcoding.settings.container.hint':
		'MP4 plays in the browser without repacking. A file with picture subtitles (PGS) or styled subtitles (ASS) stays MKV, so nothing is lost.',
	'transcoding.container.keep': 'Keep (MP4 stays MP4, otherwise MKV)',
	'transcoding.container.mp4': 'MP4',
	'transcoding.settings.quality': 'Quality',
	'transcoding.settings.quality.hint': 'Higher means larger files.',
	'transcoding.quality.high': 'High',
	'transcoding.quality.medium': 'Medium',
	'transcoding.quality.small': 'Small',
	'transcoding.settings.keepHdr': 'Keep HDR',
	'transcoding.settings.keepHdr.hint':
		'Off: HDR films become SDR, which looks right on every screen.',
	'transcoding.settings.torrents': 'Torrents',
	'transcoding.settings.seedHours': 'Seed time before converting (hours)',
	'transcoding.settings.seedHours.hint':
		'Files from torrents wait until the torrent has seeded this long (72 is three days). 0: at once.',
	'transcoding.settings.deleteTorrent': 'Delete the torrent afterwards',
	'transcoding.settings.deleteTorrent.hint':
		'Once all files of a torrent are converted and its seed time is reached, Filmarr deletes it with its files in the download folder. Only then is the space free.',
	'transcoding.settings.when': 'When',
	'transcoding.settings.pause': 'Only while nobody is watching',
	'transcoding.settings.pause.hint': 'Filmarr asks Jellyfin.',
	'transcoding.settings.stop': 'Cancel the running conversion when someone watches',
	'transcoding.settings.stop.hint':
		'It starts over later. Off: it runs to the end, only no new one starts.',
	'transcoding.settings.window': 'Existing files only inside the time window',
	'transcoding.settings.window.hint':
		'New downloads and files you pick yourself do not wait for it.',
	'transcoding.settings.windowStart': 'Window from',
	'transcoding.settings.windowStart.hint': 'A time like 02:00.',
	'transcoding.settings.windowEnd': 'Window until',
	'transcoding.settings.tdarr': 'Tdarr',
	'transcoding.settings.cache': 'Working folder in Tdarr',
	'transcoding.settings.cache.hint':
		'Tdarr writes the new file there, e.g. /temp. It needs room for a whole file.',
	'transcoding.settings.pathMap': 'Paths',
	'transcoding.settings.pathMap.hint':
		'Only needed if Tdarr sees the media under other paths than Radarr and Sonarr, e.g. /data/media=/media. Separate several with semicolons.',
	'transcoding.error.paths':
		'Write the paths as /path/in/radarr=/path/in/tdarr, several with semicolons.',
	'transcoding.error.time': 'A time like 02:00.',
	'transcoding.error.folder': 'A path like /temp.',

	'job.transcoding.run': 'Convert large files with Tdarr'
};

export default messages;
