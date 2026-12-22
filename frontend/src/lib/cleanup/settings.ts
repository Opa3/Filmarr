import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "cleanup": when Filmarr suggests deleting something (settings page "Aufräumen"). The
 * limits are the backend's (core/settings/sections/cleanup.py).
 */
export const cleanupSettings: SectionDef = {
	section: 'cleanup',
	title: 'cleanup.settings.title',
	description: 'cleanup.settings.text',
	fields: [
		{
			name: 'watched_months',
			kind: 'number',
			label: 'cleanup.settings.watchedMonths',
			help: 'cleanup.settings.watchedMonths.hint',
			min: 1,
			max: 120
		},
		{
			name: 'never_months',
			kind: 'number',
			label: 'cleanup.settings.neverMonths',
			help: 'cleanup.settings.neverMonths.hint',
			min: 1,
			max: 120
		},
		{
			name: 'large_gb',
			kind: 'number',
			label: 'cleanup.settings.largeGb',
			help: 'cleanup.settings.largeGb.hint',
			min: 1,
			max: 100000
		},
		{
			name: 'large_months',
			kind: 'number',
			label: 'cleanup.settings.largeMonths',
			help: 'cleanup.settings.largeMonths.hint',
			min: 1,
			max: 120
		},
		{
			name: 'seasons',
			kind: 'toggle',
			label: 'cleanup.settings.seasons',
			help: 'cleanup.settings.seasons.hint'
		}
	]
};
