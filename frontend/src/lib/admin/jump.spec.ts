import { describe, expect, it } from 'vitest';
import { findTargets, fit, type JumpTarget } from './jump.ts';

const targets: JumpTarget[] = [
	{ id: 'overview', label: 'Übersicht', href: '/' },
	{ id: 'titles', label: 'Filme & Serien', href: '/titles' },
	{ id: 'requests', label: 'Anfragen', href: '/requests' },
	{ id: 'system', label: 'System', href: '/system' },
	{ id: 'set-general', label: 'Allgemein', hint: 'Einstellungen', href: '/settings/general' },
	{ id: 'set-security', label: 'Anmeldung', hint: 'Einstellungen', href: '/settings/security' }
];

function ids(query: string): string[] {
	return findTargets(targets, query).map((target) => target.id);
}

describe('findTargets', () => {
	it('shows everything in its order while nothing is typed', () => {
		expect(ids('')).toEqual(targets.map((target) => target.id));
		expect(ids('   ')).toHaveLength(targets.length);
	});

	it('finds a page by the beginning of its name', () => {
		expect(ids('sys')).toEqual(['system']);
		expect(ids('an')).toEqual(['requests', 'set-security']);
	});

	it('does not mind capitals and umlauts typed plainly', () => {
		expect(ids('UBER')).toEqual(['overview']);
		expect(ids('übersicht')).toEqual(['overview']);
	});

	it('finds a word inside the name, after the names that begin with it', () => {
		expect(ids('serien')).toEqual(['titles']);
		expect(ids('s')).toEqual(['system', 'titles']);
	});

	it('takes several words, in the name or in where it belongs', () => {
		expect(ids('einst anm')).toEqual(['set-security']);
		expect(ids('einstellungen')).toEqual(['set-general', 'set-security']);
	});

	it('leaves out what does not fit', () => {
		expect(ids('xyz')).toEqual([]);
		expect(fit(targets[0], 'sicht')).toBeNull();
	});
});
