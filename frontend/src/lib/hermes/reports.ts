import { testReports } from '#lib/api/hermes.ts';
import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "hermes_reports" as a form: the switch, the address of the route in Hermes and
 * whether every request is reported. The secret of the route is made by Filmarr and has a card
 * of its own (`HermesReports`), because it is shown once and never typed in.
 */
export const hermesReports: SectionDef = {
	section: 'hermes_reports',
	title: 'hermes.reports.title',
	description: 'hermes.reports.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'hermes.reports.enabled',
			help: 'hermes.reports.enabled.hint'
		},
		{
			name: 'webhook_url',
			kind: 'url',
			label: 'hermes.reports.url',
			help: 'hermes.reports.url.hint',
			placeholder: 'http://hermes:8644/webhooks/filmarr'
		},
		{
			name: 'all_requests',
			kind: 'toggle',
			label: 'hermes.reports.all',
			help: 'hermes.reports.all.hint'
		}
	],
	ignore: ['webhook_secret_set'],
	test: testReports,
	testLabel: 'hermes.reports.test'
};
