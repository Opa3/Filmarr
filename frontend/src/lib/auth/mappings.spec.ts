import type { RoleMapping } from '#lib/api/auth.ts';
import { describe, expect, it } from 'vitest';
import { cleanName, rowErrors, sameMappings, toMappings, toRows } from './mappings.ts';

const saved: RoleMapping[] = [
	{ source: 'group', value: 'filmarr-admins', role: 'admin' },
	{ source: 'role', value: 'media-admin', role: 'admin' }
];

describe('cleanName', () => {
	it('drops spaces around the name and slashes at its ends, like the backend', () => {
		expect(cleanName('  /filmarr-admins/ ')).toBe('filmarr-admins');
		expect(cleanName('/media/admins')).toBe('media/admins');
		expect(cleanName(' / ')).toBe('');
	});
});

describe('toMappings', () => {
	it('keeps the role of each row, with the cleaned name', () => {
		expect(toMappings([{ source: 'group', value: ' /filmarr-admins ', role: 'admin' }])).toEqual([
			{ source: 'group', value: 'filmarr-admins', role: 'admin' }
		]);
	});

	it('is the way back of toRows', () => {
		expect(toMappings(toRows(saved))).toEqual(saved);
		const readers: RoleMapping[] = [{ source: 'group', value: 'family', role: 'reader' }];
		expect(toMappings(toRows(readers))).toEqual(readers);
	});
});

describe('rowErrors', () => {
	it('finds nothing wrong with different rows', () => {
		expect(rowErrors(toRows(saved))).toEqual([null, null]);
		// The same name as a group and as a role are two different things.
		expect(
			rowErrors([
				{ source: 'group', value: 'admins', role: 'admin' },
				{ source: 'role', value: 'admins', role: 'admin' }
			])
		).toEqual([null, null]);
	});

	it('asks for a name', () => {
		expect(
			rowErrors([
				{ source: 'group', value: ' ', role: 'admin' },
				{ source: 'role', value: '/', role: 'admin' }
			])
		).toEqual(['security.roles.error.value', 'security.roles.error.value']);
	});

	it('marks the later one of two rows that say the same', () => {
		expect(
			rowErrors([
				{ source: 'group', value: 'admins', role: 'admin' },
				{ source: 'group', value: '/admins', role: 'admin' }
			])
		).toEqual([null, 'security.roles.error.duplicate']);
	});
});

describe('sameMappings', () => {
	it('sees no change while the rows say what is saved', () => {
		expect(sameMappings(toRows(saved), saved)).toBe(true);
		expect(
			sameMappings([{ source: 'group', value: '/filmarr-admins', role: 'admin' }], [saved[0]])
		).toBe(true);
	});

	it('sees a changed name, kind or role, another order and another number of rows', () => {
		const rows = toRows(saved);

		expect(sameMappings([{ ...rows[0], value: 'others' }, rows[1]], saved)).toBe(false);
		expect(sameMappings([{ ...rows[0], source: 'role' }, rows[1]], saved)).toBe(false);
		expect(sameMappings([{ ...rows[0], role: 'reader' }, rows[1]], saved)).toBe(false);
		expect(sameMappings([rows[1], rows[0]], saved)).toBe(false);
		expect(sameMappings([rows[0]], saved)).toBe(false);
		expect(sameMappings([], [])).toBe(true);
	});
});
