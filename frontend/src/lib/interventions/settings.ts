import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "problems": how long a cause has to last before Filmarr asks a person (settings page
 * "Eingriffe"), and the switch that lets Filmarr let go of a stuck download by itself (off). The
 * limits are the backend's (core/settings/sections/problems.py).
 */
export const interventionSettings: SectionDef = {
	section: 'problems',
	title: 'interventions.settings.title',
	description: 'interventions.settings.text',
	fields: [
		{
			name: 'stalled_after_minutes',
			kind: 'number',
			label: 'interventions.settings.stalled',
			help: 'interventions.settings.stalled.hint',
			min: 5,
			max: 7 * 24 * 60
		},
		{
			name: 'not_found_after_hours',
			kind: 'number',
			label: 'interventions.settings.notFound',
			help: 'interventions.settings.notFound.hint',
			min: 1,
			max: 90 * 24
		},
		{
			name: 'not_in_jellyfin_after_minutes',
			kind: 'number',
			label: 'interventions.settings.notInJellyfin',
			help: 'interventions.settings.notInJellyfin.hint',
			min: 5,
			max: 7 * 24 * 60
		},
		{
			name: 'subtitles_after_hours',
			kind: 'number',
			label: 'interventions.settings.subtitles',
			help: 'interventions.settings.subtitles.hint',
			min: 1,
			max: 90 * 24
		},
		{
			name: 'disk_free_min_gb',
			kind: 'number',
			label: 'interventions.settings.disk',
			help: 'interventions.settings.disk.hint',
			min: 0,
			max: 100_000
		},
		{ name: 'heading_heal', kind: 'heading', label: 'interventions.settings.heal.heading' },
		{
			name: 'heal_stalled',
			kind: 'toggle',
			label: 'interventions.settings.heal',
			help: 'interventions.settings.heal.hint'
		},
		{
			name: 'heal_after_hours',
			kind: 'number',
			label: 'interventions.settings.healAfter',
			help: 'interventions.settings.healAfter.hint',
			min: 1,
			max: 30 * 24,
			when: { field: 'heal_stalled', equals: true }
		}
	]
};
