import type { Role, RoleMapping, RoleSource } from '#lib/api/auth.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

/**
 * One row of the form "Wer darf herein?": a group or a Keycloak role, and whether it makes an
 * admin or a reader.
 */
export interface MappingRow {
	source: RoleSource;
	value: string;
	role: Role;
}

/**
 * The name as the backend keeps it (`_name` in core/settings/sections/auth.py): without spaces
 * around it and without slashes at its ends, so `/filmarr-admins` and `filmarr-admins` are one.
 */
export function cleanName(value: string): string {
	return value.trim().replace(/^\/+|\/+$/g, '');
}

export function toRows(mappings: readonly RoleMapping[]): MappingRow[] {
	return mappings.map(({ source, value, role }) => ({ source, value, role }));
}

/** What a save sends. */
export function toMappings(rows: readonly MappingRow[]): RoleMapping[] {
	return rows.map((row) => ({ source: row.source, value: cleanName(row.value), role: row.role }));
}

/**
 * What is wrong with each row, `null`: nothing. A row needs a name, and the same group or role
 * may stand there only once (the later row gets the message). The backend refuses both too.
 */
export function rowErrors(rows: readonly MappingRow[]): (MessageKey | null)[] {
	const seen = new Set<string>();
	return rows.map((row) => {
		const name = cleanName(row.value);
		if (!name) return 'security.roles.error.value';
		const key = `${row.source}:${name}`;
		if (seen.has(key)) return 'security.roles.error.duplicate';
		seen.add(key);
		return null;
	});
}

/** Whether the rows say the same as what is saved, in the same order. */
export function sameMappings(rows: readonly MappingRow[], saved: readonly RoleMapping[]): boolean {
	return (
		rows.length === saved.length &&
		rows.every(
			(row, index) =>
				row.source === saved[index].source &&
				cleanName(row.value) === saved[index].value &&
				row.role === saved[index].role
		)
	);
}
