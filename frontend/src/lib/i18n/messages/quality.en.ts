import type de from './quality.de.ts';

const messages: Record<keyof typeof de, string> = {
	'quality.settings.tab': 'Quality',
	'quality.settings.title': 'Quality',
	'quality.settings.text':
		'How sharp, how big and in which language films and series should be. Filmarr enters the rules as the profile “Filmarr” in Radarr, Sonarr and Bazarr. While switched off, Filmarr changes nothing there.',
	'quality.settings.enabled': 'Apply the quality rules',
	'quality.settings.enabled.hint':
		'Off: Radarr, Sonarr and Bazarr stay as they are. On: Filmarr creates the profile “Filmarr” and keeps it up to date. You decide further down which titles get it.',

	'quality.settings.resolution': 'Resolution',
	'quality.settings.minResolution': 'Lowest resolution',
	'quality.settings.minResolution.hint': 'Anything below is not downloaded.',
	'quality.settings.maxResolution': 'Highest resolution',
	'quality.settings.maxResolution.hint':
		'1080p means: no 4K. Anything above is never downloaded; a 4K file that is already there stays.',
	'quality.settings.upgrades': 'Fetch better versions later',
	'quality.settings.upgrades.hint':
		'Radarr and Sonarr replace a file when a better one appears: a higher resolution up to the highest above, or more of the wanted languages. Off: what is there stays.',
	'quality.resolution.480': '480p (SD)',
	'quality.resolution.720': '720p (HD)',
	'quality.resolution.1080': '1080p (Full HD)',
	'quality.resolution.2160': '2160p (4K)',

	'quality.settings.size': 'Size',
	'quality.settings.maxMovie': 'Film: at most (GB)',
	'quality.settings.maxMovie.hint': 'A bigger release is not downloaded. 0: no limit.',
	'quality.settings.maxEpisode': 'Single episode: at most (GB)',
	'quality.settings.maxEpisode.hint':
		'A bigger release is not downloaded. Episodes numbered by date (daily shows) have no limit. 0: no limit.',
	'quality.settings.maxSeason': 'Whole season as one pack: at most (GB)',
	'quality.settings.maxSeason.hint':
		'Applies to a pack with a whole season. A pack with several episodes, but not the whole season, has no limit. 0: no limit.',

	'quality.settings.audio': 'Audio',
	'quality.settings.audio.first': 'Audio: first choice',
	'quality.settings.audio.first.hint':
		'A release in this language is preferred to any other, even one with a higher resolution. With the same language the higher resolution wins.',
	'quality.settings.audio.second': 'Audio: second choice',
	'quality.settings.audio.second.hint':
		'If there is no release in the first, this one is taken, for example English when there is nothing in German.',
	'quality.settings.audio.third': 'Audio: third choice',
	'quality.settings.audio.fourth': 'Audio: fourth choice',
	'quality.settings.audioOriginal': 'The original language of the title as the last choice',
	'quality.settings.audioOriginal.hint':
		'A Korean film that only exists in the original is taken too.',
	'quality.settings.audioRequired': 'Only releases in one of these languages',
	'quality.settings.audioRequired.hint':
		'Off: if there is none in these languages, another release is still downloaded. The languages then only decide which of several is chosen.',

	'quality.settings.subtitles': 'Subtitles (Bazarr)',
	'quality.settings.subtitles.first': 'Subtitles: first language',
	'quality.settings.subtitles.first.hint': 'All four empty: Filmarr changes nothing in Bazarr.',
	'quality.settings.subtitles.second': 'Subtitles: second language',
	'quality.settings.subtitles.third': 'Subtitles: third language',
	'quality.settings.subtitles.fourth': 'Subtitles: fourth language',
	'quality.settings.subtitleSkip': 'No subtitle in a language the audio already has',
	'quality.settings.subtitleSkip.hint': 'A German film then gets no German subtitle.',

	'quality.language.none': '— none —',
	'quality.language.de': 'German',
	'quality.language.en': 'English',
	'quality.language.fr': 'French',
	'quality.language.es': 'Spanish',
	'quality.language.it': 'Italian',
	'quality.language.nl': 'Dutch',
	'quality.language.pt': 'Portuguese',
	'quality.language.ru': 'Russian',
	'quality.language.pl': 'Polish',
	'quality.language.tr': 'Turkish',
	'quality.language.ja': 'Japanese',
	'quality.language.ko': 'Korean',
	'quality.language.zh': 'Chinese',
	'quality.language.sv': 'Swedish',
	'quality.language.da': 'Danish',
	'quality.language.fi': 'Finnish',

	'quality.status.title': 'State in the services',
	'quality.status.text':
		'What Filmarr has entered in Radarr, Sonarr and Bazarr and how many titles are on the profile “Filmarr” already.',
	'quality.status.off': 'The rules are switched off. Filmarr changes nothing in the services.',
	'quality.status.unwritten':
		'The rules are saved. Filmarr writes them to the services within six hours, or at once with “Write now”.',
	'quality.service.not_connected': 'Not connected',
	'quality.service.error': 'Not reachable',
	'quality.service.ready': 'Profile entered',
	'quality.service.no_profile': 'No profile yet',
	'quality.connect': 'Set up the connection',
	'quality.titles': 'Titles on the profile: {on} of {total}',
	'quality.elsewhere': 'The others are on: {profiles}',
	'quality.noProfile': 'no profile',

	'quality.seerr.ok': 'Seerr gives new titles in {service} the profile “Filmarr”.',
	'quality.seerr.other':
		'Seerr adds new titles in {service} with another profile. In Seerr, press “Test” on the server “{server}”, then pick the default profile “Filmarr” and save, or new titles only change with “Apply to titles”.',
	'quality.seerr.later':
		'Once the profile “Filmarr” exists in {service} (“Write now”), you can pick it as the default profile in Seerr.',
	'quality.seerr.error': 'Seerr could not be asked: {reason}',

	'quality.last': 'Last written',
	'quality.last.title': 'Last write',
	'quality.state.done': 'Written',
	'quality.state.unchanged': 'Unchanged',
	'quality.state.skipped': 'Skipped',
	'quality.state.failed': 'Failed',
	'quality.change.formats': 'formats',
	'quality.change.profile': 'profile',
	'quality.change.removed': 'old formats removed',
	'quality.change.languages': 'languages',
	'quality.change.default': 'default for new titles',
	'quality.reason.no_connection': 'not connected',
	'quality.reason.no_languages': 'no subtitle language chosen',

	'quality.sync': 'Write now',
	'quality.syncing': 'Writing …',
	'quality.sync.hint': 'Writes the rules to the services now. No title is moved.',
	'quality.sync.done': 'Written.',
	'quality.sync.nothing':
		'Nothing written: every service was skipped, see “Last write” for details.',
	'quality.sync.failed': 'It did not work everywhere, see “Last write” for details.',

	'quality.apply': 'Apply to titles …',
	'quality.apply.hint': 'Moves existing films and series onto the profile “Filmarr”.',
	'quality.apply.intro':
		'Filmarr writes the rules to the services and moves these titles onto the profile “Filmarr”:',
	'quality.apply.row': '{service}: {count} of {total}',
	'quality.apply.keeps':
		'Files, monitoring and folders stay as they are, and nothing is deleted. A file above the highest resolution stays even when better versions are fetched. Radarr and Sonarr replace one that is too small, too big or without a wanted language only if “Fetch better versions later” is on and a fitting release appears.',
	'quality.apply.go': 'Move them now',
	'quality.applying': 'Moving …',
	'quality.apply.nothing': 'All titles are on the profile “Filmarr” already.',
	'quality.apply.noService': 'No service is connected, so there is nothing to move.',
	'quality.apply.done': 'Moved: {moved}.',
	'quality.apply.none': 'There was nothing to move.',
	'quality.apply.failed': 'Not everything could be moved: {reason}',
	'quality.apply.partly': 'Moved: {moved}. Not everything could be moved: {reason}',
	'quality.apply.slow':
		'With many titles this takes a few minutes, above all in Bazarr. If the connection drops before it ends, Filmarr keeps going; look at “Titles on the profile” later.',
	'quality.cancel': 'Cancel',
	'quality.close': 'Close',
	'quality.error.disabled': 'The rules are switched off. Switch them on and save first.',
	'quality.error.busy': 'A sync or a move is running right now. Try again in a moment.',
	'quality.error.duplicate': 'Each language may only be listed once.',
	'quality.error.range': 'The lowest resolution must not be above the highest.',
	'quality.error.unreachable': 'A service could not be asked: {reason}',

	'job.quality.sync': 'Write the quality rules to Radarr, Sonarr and Bazarr'
};

export default messages;
