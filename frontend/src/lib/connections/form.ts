/**
 * The form of the dialog that creates or changes a connection, kept apart from the component
 * so it can be tested on its own. A new connection is sent whole (`draftOf`), a stored one only
 * with what differs (`changesOf`), and "Verbindung testen" sends the same.
 */
import type {
	Connection,
	ConnectionChanges,
	ConnectionDraft,
	ConnectionKindInfo
} from '#lib/api/connections.ts';
import type { Text } from '#lib/i18n/translate.ts';
import { sameServer } from '#lib/settings/form.ts';
import { hasCategories } from './kinds.ts';

export interface ConnectionForm {
	name: string;
	base_url: string;
	public_url: string;
	username: string;
	/** Newly typed. Empty: keep the stored one. */
	api_key: string;
	/** Remove the stored key on save. */
	api_key_removed: boolean;
	password: string;
	password_removed: boolean;
	/** Categories, separated by commas. */
	categories: string;
}

type KindOf = Pick<ConnectionKindInfo, 'kind' | 'authentication' | 'options'>;

export function formOf(connection: Connection | null): ConnectionForm {
	return {
		name: connection?.name ?? '',
		base_url: connection?.base_url ?? '',
		public_url: connection?.public_url ?? '',
		username: connection?.username ?? '',
		api_key: '',
		api_key_removed: false,
		password: '',
		password_removed: false,
		categories: (connection?.options.categories ?? []).join(', ')
	};
}

/** The categories as a list: trimmed, without empty ones, each once (case does not count). */
export function parseCategories(text: string): string[] {
	const seen = new Set<string>();
	const categories: string[] = [];
	for (const part of text.split(/[,\n]/)) {
		const category = part.trim();
		if (!category || seen.has(category.toLowerCase())) continue;
		seen.add(category.toLowerCase());
		categories.push(category);
	}
	return categories;
}

/** As the backend stores an address: without spaces and the slash at the end. */
export function cleanAddress(value: string): string {
	return value.trim().replace(/\/+$/, '');
}

function usesLogin(info: KindOf): boolean {
	return info.authentication === 'api_key_or_login';
}

/** A new connection from the form. */
export function draftOf(info: KindOf, form: ConnectionForm): ConnectionDraft {
	const draft: ConnectionDraft = { kind: info.kind, base_url: cleanAddress(form.base_url) };
	if (form.name.trim()) draft.name = form.name.trim();
	if (form.public_url.trim()) draft.public_url = cleanAddress(form.public_url);
	if (form.api_key.trim()) draft.api_key = form.api_key.trim();
	if (usesLogin(info)) {
		if (form.username.trim()) draft.username = form.username.trim();
		if (form.password) draft.password = form.password;
	}
	if (hasCategories(info)) draft.options = { categories: parseCategories(form.categories) };
	return draft;
}

function sameList(a: readonly string[], b: readonly string[]): boolean {
	return a.length === b.length && a.every((value, index) => value === b[index]);
}

/** Only what differs from the stored connection. A secret is sent when typed, `null` removes. */
export function changesOf(
	info: KindOf,
	connection: Connection,
	form: ConnectionForm
): ConnectionChanges {
	const changes: ConnectionChanges = {};
	const name = form.name.trim();
	if (name !== connection.name) changes.name = name;
	const baseUrl = cleanAddress(form.base_url);
	if (baseUrl !== connection.base_url) changes.base_url = baseUrl;
	const publicUrl = cleanAddress(form.public_url);
	if (publicUrl !== (connection.public_url ?? '')) changes.public_url = publicUrl || null;

	if (form.api_key_removed && connection.api_key_set) changes.api_key = null;
	else if (form.api_key.trim()) changes.api_key = form.api_key.trim();

	if (usesLogin(info)) {
		const username = form.username.trim();
		if (username !== (connection.username ?? '')) changes.username = username || null;
		if (form.password_removed && connection.password_set) changes.password = null;
		else if (form.password) changes.password = form.password;
	}

	if (hasCategories(info)) {
		const categories = parseCategories(form.categories);
		if (!sameList(categories, connection.options.categories ?? [])) {
			changes.options = { categories };
		}
	}
	return changes;
}

const ADDRESS = /^https?:\/\/\S+$/i;

/**
 * What the browser can check before sending, so the common mistakes get a translated message.
 * The backend checks everything again (422, English).
 */
export function formErrors(
	info: KindOf,
	form: ConnectionForm,
	connection: Connection | null
): Record<string, Text> {
	const errors: Record<string, Text> = {};
	const baseUrl = form.base_url.trim();
	if (!baseUrl) errors.base_url = { key: 'settings.error.required' };
	else if (!ADDRESS.test(baseUrl)) errors.base_url = { key: 'settings.error.url' };
	const publicUrl = form.public_url.trim();
	if (publicUrl && !ADDRESS.test(publicUrl)) errors.public_url = { key: 'settings.error.url' };

	const keepsKey = Boolean(connection?.api_key_set) && !form.api_key_removed;
	const hasKey = Boolean(form.api_key.trim()) || keepsKey;
	if (info.authentication === 'api_key' && !hasKey) {
		errors.api_key = { key: 'connections.error.apiKey' };
	}
	if (usesLogin(info)) {
		const keepsPassword = Boolean(connection?.password_set) && !form.password_removed;
		const hasPassword = Boolean(form.password) || keepsPassword;
		if (hasPassword && !form.username.trim()) {
			errors.username = { key: 'connections.error.username' };
		}
	}

	// A stored credential stays with its server, for another one it has to be typed again.
	if (connection && baseUrl && !sameServer(connection.base_url, baseUrl)) {
		const again: Text = { key: 'settings.error.secretAgain' };
		if (keepsKey && !form.api_key.trim()) errors.api_key = again;
		if (connection.password_set && !form.password_removed && !form.password) {
			errors.password = again;
		}
	}
	return errors;
}

/**
 * Field errors of the backend (`fieldErrors`) by the fields of the form: `options.categories.0`
 * belongs to `categories`.
 */
export function formFieldOf(apiField: string): string {
	return apiField.startsWith('options') ? 'categories' : apiField.split('.')[0];
}
