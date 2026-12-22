import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "settings_search" as a form (Einstellungen → Verbindungen, below the overview): the
 * switch of the search across the settings of both apps. The search field itself is always there.
 */
export const settingsSearch: SectionDef = {
	section: 'settings_search',
	title: 'settingsSearch.switch.title',
	description: 'settingsSearch.switch.description',
	fields: [
		{
			name: 'other_app',
			kind: 'toggle',
			label: 'settingsSearch.switch.otherApp',
			help: 'settingsSearch.switch.otherAppHelp'
		}
	]
};
