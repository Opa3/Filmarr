import { testAudioarr } from '#lib/api/companions.ts';
import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "audioarr" as a form (Einstellungen → Verbindungen, below the cards of the services):
 * the sister app for audiobooks. It is no service of the stack, so it has no card.
 */
export const audioarr: SectionDef = {
	section: 'audioarr',
	title: 'connections.audioarr.title',
	description: 'connections.audioarr.text',
	fields: [
		{
			name: 'url',
			kind: 'url',
			label: 'connections.audioarr.url',
			help: 'connections.audioarr.url.hint',
			placeholder: 'http://audioarr:8585'
		},
		{
			name: 'api_key',
			kind: 'secret',
			label: 'connections.audioarr.apiKey',
			help: 'connections.audioarr.apiKey.hint',
			sentTo: ['url']
		},
		{
			name: 'public_url',
			kind: 'url',
			label: 'connections.audioarr.publicUrl',
			help: 'connections.audioarr.publicUrl.hint',
			placeholder: 'https://audiobooks.example.com'
		},
		{
			name: 'share_settings',
			kind: 'toggle',
			label: 'connections.audioarr.share',
			help: 'connections.audioarr.share.hint'
		},
		{
			name: 'audiobooks_in_suggestions',
			kind: 'toggle',
			label: 'connections.audioarr.audiobooks',
			help: 'connections.audioarr.audiobooks.hint'
		}
	],
	test: testAudioarr
};
