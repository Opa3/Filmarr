import type { Connection, ConnectionKindInfo } from '#lib/api/connections.ts';
import { describe, expect, it } from 'vitest';
import {
	changesOf,
	cleanAddress,
	draftOf,
	formErrors,
	formFieldOf,
	formOf,
	parseCategories
} from './form.ts';

const radarr: ConnectionKindInfo = {
	kind: 'radarr',
	label: 'Radarr',
	authentication: 'api_key',
	default_port: 7878,
	options: { properties: {} },
	webhooks: true,
	installs_webhook: true,
	adapter_available: true
};

const qbittorrent: ConnectionKindInfo = {
	...radarr,
	kind: 'qbittorrent',
	label: 'qBittorrent',
	authentication: 'api_key_or_login',
	default_port: 8080,
	options: { properties: { categories: { type: 'array' } } },
	webhooks: false,
	installs_webhook: false
};

function stored(values: Partial<Connection> = {}): Connection {
	return {
		id: 1,
		kind: 'radarr',
		name: 'Radarr',
		base_url: 'http://radarr:7878',
		public_url: null,
		link_url: 'http://radarr:7878',
		username: null,
		api_key_set: true,
		password_set: false,
		options: {},
		enabled: true,
		state: 'ok',
		checked_at: null,
		last_ok_at: null,
		failures: 0,
		version: '6.0.4.10291',
		instance_name: 'Radarr',
		last_error: null,
		webhook_path: '/api/hooks/radarr',
		last_webhook_at: null,
		created_at: '2026-12-10T12:00:00Z',
		updated_at: '2026-12-10T12:00:00Z',
		...values
	};
}

describe('parseCategories', () => {
	it('splits, trims and keeps each category once', () => {
		expect(parseCategories(' movies, tv ,, Movies\nradarr ')).toEqual(['movies', 'tv', 'radarr']);
		expect(parseCategories('  ')).toEqual([]);
	});
});

describe('cleanAddress', () => {
	it('drops spaces and the slash at the end', () => {
		expect(cleanAddress(' http://radarr:7878/ ')).toBe('http://radarr:7878');
	});
});

describe('draftOf', () => {
	it('sends what was filled in, and the name only if given', () => {
		const form = {
			...formOf(null),
			base_url: 'http://radarr:7878/',
			api_key: ' key '
		};

		expect(draftOf(radarr, form)).toEqual({
			kind: 'radarr',
			base_url: 'http://radarr:7878',
			api_key: 'key'
		});
	});

	it('sends login and categories for qBittorrent', () => {
		const form = {
			...formOf(null),
			name: 'Torrents',
			base_url: 'http://qbittorrent:8080',
			username: 'admin',
			password: 'secret',
			categories: 'radarr, tv-sonarr'
		};

		expect(draftOf(qbittorrent, form)).toEqual({
			kind: 'qbittorrent',
			name: 'Torrents',
			base_url: 'http://qbittorrent:8080',
			username: 'admin',
			password: 'secret',
			options: { categories: ['radarr', 'tv-sonarr'] }
		});
	});

	it('leaves the login out where the kind has none', () => {
		const form = { ...formOf(null), base_url: 'http://radarr:7878', username: 'x', password: 'y' };

		expect(draftOf(radarr, form)).toEqual({ kind: 'radarr', base_url: 'http://radarr:7878' });
	});
});

describe('changesOf', () => {
	it('is empty while nothing changed, and an empty key keeps the stored one', () => {
		const connection = stored();

		expect(changesOf(radarr, connection, formOf(connection))).toEqual({});
	});

	it('sends what differs; emptied addresses and removed secrets become null', () => {
		const connection = stored({ public_url: 'https://radarr.example' });
		const form = {
			...formOf(connection),
			name: 'Radarr 4K',
			base_url: 'http://radarr4k:7878/',
			public_url: '',
			api_key_removed: true
		};

		expect(changesOf(radarr, connection, form)).toEqual({
			name: 'Radarr 4K',
			base_url: 'http://radarr4k:7878',
			public_url: null,
			api_key: null
		});
	});

	it('sends a new key, a new login and changed categories', () => {
		const connection = stored({
			kind: 'qbittorrent',
			username: 'admin',
			password_set: true,
			options: { categories: ['radarr'] }
		});
		const form = {
			...formOf(connection),
			api_key: 'qbt_new',
			username: '',
			password_removed: true,
			categories: 'radarr, sonarr'
		};

		expect(changesOf(qbittorrent, connection, form)).toEqual({
			api_key: 'qbt_new',
			username: null,
			password: null,
			options: { categories: ['radarr', 'sonarr'] }
		});
		expect(changesOf(qbittorrent, connection, formOf(connection))).toEqual({});
	});
});

describe('formErrors', () => {
	it('wants an address and, for most services, an API key', () => {
		expect(formErrors(radarr, formOf(null), null)).toEqual({
			base_url: { key: 'settings.error.required' },
			api_key: { key: 'connections.error.apiKey' }
		});
		expect(
			formErrors(radarr, { ...formOf(null), base_url: 'radarr:7878', public_url: 'x' }, null)
		).toMatchObject({
			base_url: { key: 'settings.error.url' },
			public_url: { key: 'settings.error.url' }
		});
	});

	it('takes the stored key unless it is to be removed', () => {
		const connection = stored();

		expect(formErrors(radarr, formOf(connection), connection)).toEqual({});
		expect(
			formErrors(radarr, { ...formOf(connection), api_key_removed: true }, connection)
		).toEqual({ api_key: { key: 'connections.error.apiKey' } });
	});

	it('asks for stored credentials again when the address leads to another server', () => {
		const connection = { ...stored(), base_url: 'http://radarr:7878' };
		const at = (base_url: string) => ({ ...formOf(connection), base_url });
		const again = { api_key: { key: 'settings.error.secretAgain' } };

		expect(formErrors(radarr, at('http://other:7878'), connection)).toEqual(again);
		expect(formErrors(radarr, at('http://radarr:7879'), connection)).toEqual(again);
		expect(formErrors(radarr, at('http://RADARR:7878/radarr/'), connection)).toEqual({});
		expect(formErrors(radarr, { ...at('http://other:7878'), api_key: 'new' }, connection)).toEqual(
			{}
		);

		const login = { ...connection, api_key_set: false, password_set: true, username: 'alex' };
		const moved = { ...formOf(login), base_url: 'http://other:8080' };
		expect(formErrors(qbittorrent, moved, login)).toEqual({
			password: { key: 'settings.error.secretAgain' }
		});
		expect(formErrors(qbittorrent, { ...moved, password_removed: true }, login)).toEqual({});
	});

	it('lets qBittorrent go without a key, but a password needs a user', () => {
		const form = { ...formOf(null), base_url: 'http://qbittorrent:8080' };

		expect(formErrors(qbittorrent, form, null)).toEqual({});
		expect(formErrors(qbittorrent, { ...form, password: 'secret' }, null)).toEqual({
			username: { key: 'connections.error.username' }
		});
	});
});

describe('formFieldOf', () => {
	it('puts the errors of the options on the categories', () => {
		expect(formFieldOf('options.categories.0')).toBe('categories');
		expect(formFieldOf('base_url')).toBe('base_url');
	});
});
