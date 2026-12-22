import type de from './tour.de.ts';

const messages: Record<keyof typeof de, string> = {
	'tour.progress': 'Step {step} of {total}',
	'tour.close': 'End the tour',
	'tour.skip': 'Skip',
	'tour.back': 'Back',
	'tour.next': 'Next',
	'tour.start': 'Let’s go',
	'tour.finish': 'Done',
	'tour.restart': 'Start the tour',

	'tour.welcome.title': 'A short tour',
	'tour.welcome.text':
		'Filmarr sits between Hermes and your services. In a few steps you see where things are. The arrow keys move on too, Esc ends the tour.',
	'tour.overview.title': 'Overview',
	'tour.overview.text':
		'At a glance: whether every service can be reached, what waits for approval, what loads, what is stuck and what arrived in Jellyfin last. Every number leads to its page.',
	'tour.problems.title': 'Interventions',
	'tour.problems.text':
		'What cannot go on without you lands here, with the reason in one sentence: an import is stuck, nothing was found, a service reports an error. You decide with a button or in the chat with Hermes. The number in the navigation says how many wait.',
	'tour.requests.title': 'Requests',
	'tour.requests.text':
		'Every request from Seerr, those from Hermes too. You approve or decline waiting ones here, and for approved ones you see where the title stands.',
	'tour.titles.title': 'Films & series',
	'tour.titles.text':
		'Everything Radarr and Sonarr know, with its state. The page of a title shows its track from the request to the subtitles.',
	'tour.subtitles.title': 'Subtitles',
	'tour.subtitles.text':
		'Where Bazarr misses subtitles, in which languages and since when. From here you let Bazarr search or choose a match yourself.',
	'tour.playback.title': 'Playbacks',
	'tour.playback.text':
		'Who watched what in Jellyfin and when, and what is playing now. “Not watched lately” shows what nobody opened for a long time and how much space it takes.',
	'tour.settings.title': 'Settings',
	'tour.settings.text':
		'Under Connections you add services, under Hermes the access for the agent. Notifications, Interventions and Playbacks decide who learns what and what Filmarr may do by itself.',
	'tour.done.title': 'That’s it',
	'tour.done.text':
		'Activity, Calendar, Statistics and System are in the navigation too. You can start the tour again at any time in the menu of your account.'
};

export default messages;
