import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "dashboard" as a form (Einstellungen → Verbindungen, below the sister app): whether
 * the page "Gesamtübersicht" shows up in the navigation, and how far back "Neu" reaches.
 */
export const dashboard: SectionDef = {
	section: 'dashboard',
	title: 'dashboard.settings.title',
	description: 'dashboard.settings.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'dashboard.settings.enabled',
			help: 'dashboard.settings.enabled.hint'
		},
		{
			name: 'new_days',
			kind: 'number',
			label: 'dashboard.settings.newDays',
			help: 'dashboard.settings.newDays.hint',
			min: 1,
			max: 60,
			when: { field: 'enabled', equals: true }
		}
	]
};
