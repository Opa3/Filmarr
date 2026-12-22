import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "playback": whether Filmarr writes down playbacks and how long it keeps them
 * (settings page "Wiedergaben"). The limits are the backend's
 * (core/settings/sections/playback.py).
 */
export const playbackSettings: SectionDef = {
	section: 'playback',
	title: 'playback.settings.title',
	description: 'playback.settings.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'playback.settings.enabled',
			help: 'playback.settings.enabled.hint'
		},
		{
			name: 'keep_days',
			kind: 'number',
			label: 'playback.settings.keepDays',
			help: 'playback.settings.keepDays.hint',
			min: 0,
			max: 3650
		}
	]
};
