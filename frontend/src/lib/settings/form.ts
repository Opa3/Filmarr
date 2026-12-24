/**
 * Form state for one settings section, kept apart from the Svelte components so it can be
 * tested on its own.
 *
 * Values are held per kind (text, number, switch, secret), so every input binds to a value of
 * the right type. `changesFrom` compares them with what the API returned and yields only the
 * fields that differ: that is what a save or a connection test sends.
 */
import type { ServiceStatus } from '#lib/api/services.ts';
import type { SectionChanges } from '#lib/api/settings.ts';
import type { MessageKey, Text } from '#lib/i18n/translate.ts';

export type FieldKind = 'text' | 'url' | 'select' | 'number' | 'toggle' | 'secret' | 'heading';

export interface FieldDef {
	/** Field name in the API. */
	name: string;
	kind: FieldKind;
	/** Without a label the field name is shown (fields the UI does not know yet). */
	label?: MessageKey;
	help?: MessageKey;
	placeholder?: string;
	/** `select`: the values to choose from. */
	options?: readonly { value: string; label: MessageKey }[];
	/** Number fields: limits as in the backend, and whether empty (`null`) means "no limit". */
	min?: number;
	max?: number;
	step?: number;
	nullable?: boolean;
	/**
	 * Show the field only while another field has this value (a switch: `true` or `false`), or
	 * while one of the text fields in `alsoIn` has it (the slots of the fallback AI providers).
	 */
	when?: { field: string; equals: string | boolean; alsoIn?: readonly string[] };
	/**
	 * Secret fields: the fields with the server the secret is sent to, the address first. A stored
	 * secret stays with its server, for another one it has to be typed again.
	 */
	sentTo?: readonly string[];
}

/**
 * One section of the settings as a form: what `SectionForm` draws. A section def lives with
 * its area (src/lib/<area>/), not in a shared list.
 */
export interface SectionDef {
	/** Name of the section in the settings API, also the prefix of the ids of the inputs. */
	section: string;
	title: MessageKey;
	description?: MessageKey;
	fields: readonly FieldDef[];
	/**
	 * Values the API returns that are not settings, e.g. an address the backend works out. They
	 * get no input; the page shows them itself.
	 */
	ignore?: readonly string[];
	/**
	 * Where the values come from and go to. Left out: the settings API
	 * (`/api/v1/settings/<section>`). A section with an API of its own names it here.
	 */
	load?: () => Promise<object>;
	save?: (changes: SectionChanges) => Promise<object>;
	/**
	 * Offers "Verbindung testen". Called with the changes of the form, saved or not; nothing is
	 * saved by it.
	 */
	test?: (changes: SectionChanges) => Promise<ServiceStatus>;
	/** The label of the test button. Left out: "Verbindung testen". */
	testLabel?: MessageKey;
	/** The field errors of a refused save or test. Left out: those of the settings API. */
	errorsOf?: (error: unknown) => Record<string, string>;
}

export interface FormState {
	text: Record<string, string>;
	/** `null` while the field is empty. */
	numbers: Record<string, number | null>;
	flags: Record<string, boolean>;
	/** Newly typed secrets. Empty: keep the stored one. */
	secrets: Record<string, string>;
	/** Stored secrets to remove on save. */
	removed: Record<string, boolean>;
}

/** Section values as the API returns them. */
export type Saved = Readonly<Record<string, unknown>>;

/** Any section from the API, read field by field. */
export function asSaved(section: object): Saved {
	return section as Saved;
}

const TEXT_KINDS: ReadonlySet<FieldKind> = new Set(['text', 'url', 'select']);

export function isTextKind(kind: FieldKind): boolean {
	return TEXT_KINDS.has(kind);
}

export function emptyState(): FormState {
	return { text: {}, numbers: {}, flags: {}, secrets: {}, removed: {} };
}

export function initialState(saved: Saved, fields: readonly FieldDef[]): FormState {
	const state = emptyState();
	for (const field of fields) {
		const value = saved[field.name];
		if (isTextKind(field.kind)) state.text[field.name] = typeof value === 'string' ? value : '';
		else if (field.kind === 'number')
			state.numbers[field.name] = typeof value === 'number' ? value : null;
		else if (field.kind === 'toggle') state.flags[field.name] = value === true;
		else if (field.kind === 'secret') {
			state.secrets[field.name] = '';
			state.removed[field.name] = false;
		}
	}
	return state;
}

/** Only what differs from the saved values. A secret is sent when typed, `null` removes it. */
export function changesFrom(
	saved: Saved,
	state: FormState,
	fields: readonly FieldDef[]
): SectionChanges {
	const changes: SectionChanges = {};
	for (const field of fields) {
		const name = field.name;
		if (isTextKind(field.kind)) {
			if (name in state.text && state.text[name] !== (saved[name] ?? '')) {
				changes[name] = state.text[name];
			}
		} else if (field.kind === 'number') {
			if (name in state.numbers && state.numbers[name] !== (saved[name] ?? null)) {
				changes[name] = state.numbers[name];
			}
		} else if (field.kind === 'toggle') {
			if (name in state.flags && state.flags[name] !== (saved[name] === true)) {
				changes[name] = state.flags[name];
			}
		} else if (field.kind === 'secret') {
			const typed = state.secrets[name]?.trim() ?? '';
			if (state.removed[name] && saved[`${name}_set`] === true) changes[name] = null;
			else if (typed) changes[name] = state.secrets[name];
		}
	}
	return changes;
}

/**
 * Fields the API returns that the UI has no definition for yet, so a field added in the
 * backend is editable right away. Text, numbers, switches and secrets; lists and objects are
 * skipped, and so is everything named in `ignore`.
 */
export function extraFields(
	saved: Saved,
	fields: readonly FieldDef[],
	ignore: readonly string[] = []
): FieldDef[] {
	const known = new Set<string>(ignore);
	for (const field of fields) {
		known.add(field.name);
		if (field.kind === 'secret') known.add(`${field.name}_set`);
	}
	const extras: FieldDef[] = [];
	for (const [key, value] of Object.entries(saved)) {
		if (known.has(key)) continue;
		if (key.endsWith('_set') && typeof value === 'boolean') {
			const name = key.slice(0, -'_set'.length);
			if (!known.has(name)) extras.push({ name, kind: 'secret' });
		} else if (typeof value === 'string') {
			extras.push({ name: key, kind: 'text' });
		} else if (typeof value === 'number') {
			extras.push({ name: key, kind: 'number' });
		} else if (typeof value === 'boolean') {
			extras.push({ name: key, kind: 'toggle' });
		}
	}
	return extras;
}

/**
 * Checks the browser can do before sending, so the most common mistakes get a translated
 * message. The backend checks everything again; its messages are English.
 */
export function localErrors(
	state: FormState,
	fields: readonly FieldDef[],
	saved: Saved = {}
): Record<string, Text> {
	const errors: Record<string, Text> = {};
	for (const field of fields) {
		if (!isVisible(field, state)) continue;
		if (field.kind === 'url') {
			const value = state.text[field.name]?.trim() ?? '';
			if (value && !/^https?:\/\//i.test(value)) errors[field.name] = { key: 'settings.error.url' };
		} else if (field.kind === 'number') {
			const value = state.numbers[field.name];
			if (value === null || value === undefined || Number.isNaN(value)) {
				if (!field.nullable) errors[field.name] = { key: 'settings.error.required' };
			} else if (field.min !== undefined && value < field.min) {
				errors[field.name] = { key: 'settings.error.min', params: { min: field.min } };
			} else if (field.max !== undefined && value > field.max) {
				errors[field.name] = { key: 'settings.error.max', params: { max: field.max } };
			}
		} else if (needsSecretAgain(field, state, saved)) {
			errors[field.name] = { key: 'settings.error.secretAgain' };
		}
	}
	return errors;
}

/** The address now leads to another server than the one the stored secret was entered for. */
function needsSecretAgain(field: FieldDef, state: FormState, saved: Saved): boolean {
	if (field.kind !== 'secret' || !field.sentTo || saved[`${field.name}_set`] !== true) return false;
	if (state.removed[field.name] || state.secrets[field.name]?.trim()) return false;
	const now = (name: string): unknown => state.text[name]?.trim() ?? state.numbers[name];
	if (!now(field.sentTo[0])) return false;
	return field.sentTo.some((name) => !sameServer(now(name), saved[name]));
}

/**
 * Whether both values lead to the same server: scheme, host and port of an address, the path
 * does not matter. Other values (a host name, a port) have to be equal.
 */
export function sameServer(before: unknown, after: unknown): boolean {
	return serverOf(before) === serverOf(after);
}

function serverOf(value: unknown): unknown {
	if (typeof value !== 'string' || !URL.canParse(value)) return value;
	const { protocol, origin } = new URL(value);
	return /^https?:$/.test(protocol) ? origin : value;
}

export function isVisible(field: FieldDef, state: FormState): boolean {
	const when = field.when;
	if (!when) return true;
	if (typeof when.equals === 'boolean') return state.flags[when.field] === when.equals;
	if (state.text[when.field] === when.equals) return true;
	return when.alsoIn?.some((name) => state.text[name] === when.equals) ?? false;
}

/** The first error for a field or anything inside it (`mappings.0.value`). */
export function errorFor(errors: Record<string, string>, name: string): string | undefined {
	if (name in errors) return cleanMessage(errors[name]);
	const nested = Object.keys(errors).find((key) => key.startsWith(`${name}.`));
	return nested === undefined ? undefined : cleanMessage(errors[nested]);
}

/** The value of a field in the form, as a string to compare with an earlier one. */
export function valueOf(form: FormState, name: string): string {
	return JSON.stringify([
		form.text[name],
		form.numbers[name],
		form.flags[name],
		form.secrets[name],
		form.removed[name]
	]);
}

/** The values of the fields at hand, to tell later which of them were changed. */
export function valuesOf(form: FormState, fields: readonly FieldDef[]): Record<string, string> {
	return Object.fromEntries(fields.map((field) => [field.name, valueOf(form, field.name)]));
}

/**
 * The errors that still stand. An error goes as soon as its field holds another value than when
 * the error came up: the person is correcting it, and the next save or test checks again.
 * `values` are the values of that moment (`valuesOf`); an error of a field the form does not
 * have stays.
 */
export function standingErrors(
	errors: Record<string, string>,
	values: Record<string, string>,
	form: FormState
): Record<string, string> {
	return Object.fromEntries(
		Object.entries(errors).filter(([key]) => {
			const name = key.split('.')[0];
			return !(name in values) || values[name] === valueOf(form, name);
		})
	);
}

/** Pydantic prefixes custom checks with "Value error, ", which says nothing to a reader. */
function cleanMessage(message: string): string {
	return message.replace(/^Value error, /, '');
}
