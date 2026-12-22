import type { SectionDef } from '#lib/settings/form.ts';

/**
 * Section "book_sources": whether the page of a film or series shows the book it is based on
 * (settings page "Allgemein"). The backend's section is
 * core/settings/sections/books.py.
 */
export const bookSettings: SectionDef = {
	section: 'book_sources',
	title: 'books.settings.title',
	description: 'books.settings.text',
	fields: [
		{
			name: 'enabled',
			kind: 'toggle',
			label: 'books.settings.enabled',
			help: 'books.settings.enabled.hint'
		}
	]
};
