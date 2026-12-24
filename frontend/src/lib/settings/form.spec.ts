import type { OidcSettings } from '#lib/api/auth.ts';
import { oidc } from '#lib/auth/oidc.ts';
import { email } from '#lib/notifications/channels.ts';
import { describe, expect, it } from 'vitest';
import {
	changesFrom,
	errorFor,
	extraFields,
	initialState,
	isVisible,
	localErrors,
	standingErrors,
	valuesOf,
	type FieldDef,
	type FormState,
	type Saved,
	type SectionDef
} from './form.ts';
import { general } from './general.ts';

/** A section as a service connection will have it: address, key, a choice and limits. */
const service: SectionDef = {
	section: 'example',
	title: 'settings.title',
	fields: [
		{ name: 'url', kind: 'url' },
		{ name: 'api_key', kind: 'secret' },
		{ name: 'password', kind: 'secret' },
		{
			name: 'mode',
			kind: 'select',
			options: [
				{ value: 'all', label: 'settings.title' },
				{ value: 'tagged', label: 'settings.title' }
			]
		},
		{ name: 'tag', kind: 'text', when: { field: 'mode', equals: 'tagged' } },
		{ name: 'verify_tls', kind: 'toggle' },
		{ name: 'interval_minutes', kind: 'number', min: 1, max: 1440 },
		{
			name: 'limit',
			kind: 'number',
			nullable: true,
			min: 0,
			when: { field: 'limited', equals: true }
		},
		{ name: 'limited', kind: 'toggle' },
		{ name: 'heading_more', kind: 'heading' }
	]
};

const saved = {
	url: 'http://radarr:7878',
	api_key_set: true,
	password_set: false,
	mode: 'all',
	tag: '',
	verify_tls: true,
	interval_minutes: 5,
	limit: null,
	limited: false
};

describe('settings form', () => {
	it('starts without changes', () => {
		const state = initialState(saved, service.fields);

		expect(changesFrom(saved, state, service.fields)).toEqual({});
		expect(state.secrets).toEqual({ api_key: '', password: '' });
		expect(state.numbers).toEqual({ interval_minutes: 5, limit: null });
	});

	it('sends only changed fields', () => {
		const state = initialState(saved, service.fields);
		state.text.url = 'https://radarr.example.test';
		state.flags.verify_tls = false;

		expect(changesFrom(saved, state, service.fields)).toEqual({
			url: 'https://radarr.example.test',
			verify_tls: false
		});
	});

	it('leaves secrets out unless typed or removed', () => {
		const state = initialState(saved, service.fields);
		state.secrets.password = '   ';
		expect(changesFrom(saved, state, service.fields)).toEqual({});

		state.secrets.password = 'new-password';
		state.removed.api_key = true;
		expect(changesFrom(saved, state, service.fields)).toEqual({
			password: 'new-password',
			api_key: null
		});
	});

	it('does not remove a secret that is not stored', () => {
		const state = initialState(saved, service.fields);
		state.removed.password = true;

		expect(changesFrom(saved, state, service.fields)).toEqual({});
	});

	it('sends numbers, and null for an emptied limit', () => {
		const withLimit = { ...saved, limit: 20 };
		const state = initialState(withLimit, service.fields);
		state.numbers.limit = null;
		state.numbers.interval_minutes = 15;

		expect(changesFrom(withLimit, state, service.fields)).toEqual({
			limit: null,
			interval_minutes: 15
		});
	});

	it('sees no change in a field the API left out', () => {
		const sparse = { url: 'http://radarr:7878' };
		const state = initialState(sparse, service.fields);

		expect(changesFrom(sparse, state, service.fields)).toEqual({});
	});

	it('shows fields the UI does not know yet', () => {
		const more = { ...saved, base_path: '/radarr', timeout_seconds: 30, token_set: true, tags: [] };

		const extras = extraFields(more, service.fields);

		expect(extras).toEqual([
			{ name: 'base_path', kind: 'text' },
			{ name: 'timeout_seconds', kind: 'number' },
			{ name: 'token', kind: 'secret' }
		] satisfies FieldDef[]);
		const fields = [...service.fields, ...extras];
		const state = initialState(more, fields);
		state.numbers.timeout_seconds = 60;
		state.secrets.token = 'abc';
		expect(changesFrom(more, state, fields)).toEqual({ timeout_seconds: 60, token: 'abc' });
	});

	it('gives no input to what a section says is not a setting', () => {
		const more = { ...saved, redirect_uri: 'https://filmarr.example.test/callback' };

		expect(extraFields(more, service.fields, ['redirect_uri'])).toEqual([]);
	});

	it('checks addresses and number limits before sending', () => {
		const state = initialState(saved, service.fields);
		state.text.url = 'radarr:7878';
		state.numbers.interval_minutes = 0;
		expect(localErrors(state, service.fields)).toEqual({
			url: { key: 'settings.error.url' },
			interval_minutes: { key: 'settings.error.min', params: { min: 1 } }
		});

		state.text.url = '';
		state.numbers.interval_minutes = 5000;
		expect(localErrors(state, service.fields)).toEqual({
			interval_minutes: { key: 'settings.error.max', params: { max: 1440 } }
		});

		state.numbers.interval_minutes = null;
		expect(localErrors(state, service.fields)).toEqual({
			interval_minutes: { key: 'settings.error.required' }
		});
	});

	it('shows a field only while the field it hangs on has the value', () => {
		const state = initialState(saved, service.fields);
		const visible = () =>
			service.fields.filter((field) => isVisible(field, state)).map((f) => f.name);

		expect(visible()).not.toContain('tag');
		expect(visible()).not.toContain('limit');

		state.text.mode = 'tagged';
		state.flags.limited = true;
		expect(visible()).toContain('tag');
		expect(visible()).toContain('limit');
	});

	it('also shows a field while one of the listed text fields has the value', () => {
		const fields: FieldDef[] = [
			{ name: 'provider', kind: 'select', options: [{ value: 'a', label: 'settings.title' }] },
			{ name: 'slot', kind: 'select', options: [{ value: 'a', label: 'settings.title' }] },
			{
				name: 'key',
				kind: 'text',
				when: { field: 'provider', equals: 'a', alsoIn: ['slot'] }
			}
		];
		const state = initialState({ provider: 'x', slot: '' }, fields);
		const shown = () => isVisible(fields[2], state);

		expect(shown()).toBe(false);
		state.text.slot = 'a';
		expect(shown()).toBe(true);
		state.text.slot = '';
		state.text.provider = 'a';
		expect(shown()).toBe(true);
	});

	it('checks only fields that are shown', () => {
		const state = initialState(saved, service.fields);
		state.numbers.limit = -1;
		expect(localErrors(state, service.fields)).toEqual({});

		state.flags.limited = true;
		expect(localErrors(state, service.fields)).toEqual({
			limit: { key: 'settings.error.min', params: { min: 0 } }
		});

		// An empty limit means "no limit" and is fine.
		state.numbers.limit = null;
		expect(localErrors(state, service.fields)).toEqual({});
	});

	it('finds errors of nested fields and drops the pydantic prefix', () => {
		const errors = {
			url: 'Value error, must start with http:// or https://',
			'mappings.0.value': 'Field required'
		};

		expect(errorFor(errors, 'url')).toBe('must start with http:// or https://');
		expect(errorFor(errors, 'mappings')).toBe('Field required');
		expect(errorFor(errors, 'map')).toBeUndefined();
	});
});

describe('errors while the person corrects the form', () => {
	const fields = service.fields;

	it('keeps an error while its field is unchanged', () => {
		const form = initialState(saved, fields);
		form.text.url = 'radarr:7878';
		const values = valuesOf(form, fields);
		const errors = { url: 'must start with http:// or https://' };

		expect(standingErrors(errors, values, form)).toEqual(errors);
	});

	it('drops the error of a field that was changed since, and only that one', () => {
		const form = initialState(saved, fields);
		form.text.url = 'radarr:7878';
		form.numbers.interval_minutes = 0;
		const values = valuesOf(form, fields);
		const errors = { url: 'wrong address', interval_minutes: 'too small' };

		form.text.url = 'http://radarr:7878';

		expect(standingErrors(errors, values, form)).toEqual({ interval_minutes: 'too small' });
	});

	it('also sees typing a secret, removing one and flipping a switch as a change', () => {
		const form = initialState(saved, fields);
		const values = valuesOf(form, fields);
		const errors = { api_key: 'a', password: 'b', verify_tls: 'c' };

		form.secrets.api_key = 'new-key';
		form.removed.password = true;
		form.flags.verify_tls = false;

		expect(standingErrors(errors, values, form)).toEqual({});
	});

	it('keeps errors of nested and unknown fields until their field changes', () => {
		const form = initialState(saved, fields);
		const values = valuesOf(form, fields);
		const errors = { 'url.0': 'nested', other: 'not in the form' };

		expect(standingErrors(errors, values, form)).toEqual(errors);
		form.text.url = 'http://other:7878';
		expect(standingErrors(errors, values, form)).toEqual({ other: 'not in the form' });
	});
});

describe('section "general"', () => {
	it('wants a full address or none', () => {
		const state = initialState({ public_url: '' }, general.fields);
		expect(localErrors(state, general.fields)).toEqual({});

		state.text.public_url = 'filmarr.example.test';
		expect(localErrors(state, general.fields)).toEqual({
			public_url: { key: 'settings.error.url' }
		});

		state.text.public_url = 'https://filmarr.example.test';
		expect(localErrors(state, general.fields)).toEqual({});
		expect(changesFrom({ public_url: '' }, state, general.fields)).toEqual({
			public_url: 'https://filmarr.example.test'
		});
	});
});

describe('the Keycloak settings as a form', () => {
	const keycloak: OidcSettings = {
		enabled: false,
		issuer_url: 'https://sso.example.test/realms/home',
		client_id: 'filmarr',
		client_secret_set: true,
		provider_name: 'Keycloak',
		username_claim: 'preferred_username',
		auto_redirect: false,
		logout_at_provider: false,
		redirect_uri: 'https://filmarr.example.test/api/v1/auth/oidc/callback',
		post_logout_redirect_uri: 'https://filmarr.example.test/login'
	};
	const savedOidc = { ...keycloak };

	it('has an input for every setting and none for the addresses the backend works out', () => {
		expect(extraFields(savedOidc, oidc.fields, oidc.ignore)).toEqual([]);
	});

	it('sends what changed, and null to remove the secret', () => {
		const state = initialState(savedOidc, oidc.fields);
		state.flags.enabled = true;
		state.removed.client_secret = true;

		expect(changesFrom(savedOidc, state, oidc.fields)).toEqual({
			enabled: true,
			client_secret: null
		});
	});

	it('asks for a stored secret again when the address leads to another server', () => {
		const errorsFor = (change: (state: FormState) => void, from: Saved = savedOidc) => {
			const state = initialState(from, oidc.fields);
			change(state);
			return localErrors(state, oidc.fields, from);
		};
		const other = 'https://other.example.test/realms/home';
		const again = { client_secret: { key: 'settings.error.secretAgain' } };

		expect(errorsFor((state) => (state.text.issuer_url = other))).toEqual(again);
		// The same server, no server, a new secret, none any more, or none before.
		expect(
			errorsFor((state) => (state.text.issuer_url = 'https://SSO.example.test:443/realms/x'))
		).toEqual({});
		expect(errorsFor((state) => (state.text.issuer_url = ''))).toEqual({});
		for (const change of [
			{ secrets: { client_secret: 'new' } },
			{ removed: { client_secret: true } }
		]) {
			expect(
				errorsFor((state) => Object.assign(state, change, { text: { issuer_url: other } }))
			).toEqual({});
		}
		const none = { ...savedOidc, client_secret_set: false };
		expect(errorsFor((state) => (state.text.issuer_url = other), none)).toEqual({});
	});

	it('looks at every field that decides where a password goes', () => {
		const from = { host: 'mail.example.org', port: 587, security: 'starttls', password_set: true };
		const state = initialState(from, email.fields);
		expect(localErrors(state, email.fields, from)).not.toHaveProperty('password');

		state.text.security = 'none';
		expect(localErrors(state, email.fields, from)).toHaveProperty('password');
	});
});
