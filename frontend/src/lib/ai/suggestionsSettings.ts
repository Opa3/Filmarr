import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "suggestions" as a form (Einstellungen → KI, below the provider): whether the page
 * "Vorschläge" exists, and how much a run asks of the model.
 */
export const suggestionsSettings: SectionDef = {
	section: 'suggestions',
	title: 'suggestions.settings.title',
	description: 'suggestions.settings.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'suggestions.settings.enabled',
			help: 'suggestions.settings.enabled.hint'
		},
		{
			name: 'count',
			kind: 'number',
			label: 'suggestions.settings.count',
			help: 'suggestions.settings.count.hint',
			min: 1,
			max: 12,
			when: { field: 'enabled', equals: true }
		},
		{
			name: 'history_titles',
			kind: 'number',
			label: 'suggestions.settings.history',
			help: 'suggestions.settings.history.hint',
			min: 10,
			max: 200,
			when: { field: 'enabled', equals: true }
		}
	]
};
