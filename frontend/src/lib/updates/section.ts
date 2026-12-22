import { testUpdates } from '#lib/api/updates.ts';
import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "updates" as a form (Einstellungen → Verbindungen, below the Gesamtübersicht):
 * whether Filmarr points to a newer release, and an optional GitHub token, needed only while
 * the repository is private.
 */
export const updates: SectionDef = {
	section: 'updates',
	title: 'updates.settings.title',
	description: 'updates.settings.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'updates.settings.enabled',
			help: 'updates.settings.enabled.hint'
		},
		{
			name: 'github_token',
			kind: 'secret',
			label: 'updates.settings.token',
			help: 'updates.settings.token.hint',
			when: { field: 'enabled', equals: true }
		}
	],
	test: testUpdates
};
