import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "hermes" as a form: the switch, the language, the two switches for interventions
 * and deletions (both off until an admin switches them on) and "Personen unterscheiden" (FP-22,
 * off: every message counts as the operator's). The Seerr account has a card of its own
 * (`SeerrAccountCard`), because it is chosen from the people Seerr names.
 */
export const hermes: SectionDef = {
	section: 'hermes',
	title: 'hermes.settings.title',
	description: 'hermes.settings.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'hermes.enabled',
			help: 'hermes.enabled.hint'
		},
		{
			name: 'language',
			kind: 'select',
			label: 'hermes.language',
			help: 'hermes.language.hint',
			options: [
				{ value: 'de', label: 'hermes.language.de' },
				{ value: 'en', label: 'hermes.language.en' }
			]
		},
		{ name: 'heading_interventions', kind: 'heading', label: 'hermes.interventions' },
		{
			name: 'decisions',
			kind: 'toggle',
			label: 'hermes.decisions',
			help: 'hermes.decisions.hint'
		},
		{
			name: 'deletions',
			kind: 'toggle',
			label: 'hermes.deletions',
			help: 'hermes.deletions.hint'
		},
		{ name: 'heading_people', kind: 'heading', label: 'hermes.people.heading' },
		{
			name: 'people',
			kind: 'toggle',
			label: 'hermes.people',
			help: 'hermes.people.hint'
		}
	],
	ignore: ['seerr_user_id']
};
