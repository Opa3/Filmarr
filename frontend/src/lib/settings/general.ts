import type { SectionDef } from './form.ts';

/** Section "general": what concerns Filmarr as a whole (settings page "Allgemein"). */
export const general: SectionDef = {
	section: 'general',
	title: 'settings.general.title',
	description: 'settings.general.text',
	fields: [
		{
			name: 'public_url',
			kind: 'url',
			label: 'settings.general.publicUrl',
			help: 'settings.general.publicUrl.hint',
			placeholder: 'https://filmarr.example.org'
		}
	]
};
