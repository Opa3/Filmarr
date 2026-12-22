import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "advice" as a form (Einstellungen → KI, below the suggestions): whether an
 * intervention offers the button "Rat der KI".
 */
export const adviceSettings: SectionDef = {
	section: 'advice',
	title: 'advice.settings.title',
	description: 'advice.settings.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'advice.settings.enabled',
			help: 'advice.settings.enabled.hint'
		}
	]
};
