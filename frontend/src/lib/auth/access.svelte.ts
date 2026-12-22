import type { Role } from '#lib/api/auth.ts';

/*
 * What the person logged in may do (docs/personen.md#leser). Admins everything; a reader
 * (FP-22.3) looks at the pages that are meant for readers (`NavEntry.readers`) and changes
 * nothing, so the buttons that would change something stay away. The API refuses a reader
 * anyway (`READER_ROUTES` in backend/src/filmarr/api/security.py): hiding them only spares
 * the reader a button that would answer "admins only".
 */

export const access = $state({ readOnly: false });

/** Set from the login on every load of the layout. */
export function applyRole(role: Role | null | undefined): void {
	access.readOnly = role === 'reader';
}
