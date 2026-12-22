import type { Connection } from '#lib/api/connections.ts';
import type { Instance, TitleRequest } from '#lib/api/titles.ts';
import { describe, expect, it } from 'vitest';
import { serviceLinks } from './links.ts';

function connection(id: number, kind: Connection['kind'], link_url: string): Connection {
	return {
		id,
		kind,
		name: kind.charAt(0).toUpperCase() + kind.slice(1),
		link_url,
		enabled: true
	} as Connection;
}

const connections = [
	connection(1, 'seerr', 'https://seerr.example/'),
	connection(2, 'radarr', 'http://radarr:7878'),
	connection(3, 'sonarr', 'https://tv.example/sonarr'),
	connection(4, 'jellyfin', 'https://jf.example')
];

const instance = (connection_id: number, slug: string | null = null) =>
	({ connection_id, service_id: 9, slug }) as Instance;

describe('serviceLinks', () => {
	it('links a film to Seerr, Radarr by its TMDB ID and Jellyfin', () => {
		const links = serviceLinks(
			{
				kind: 'movie',
				tmdb_id: 872585,
				instances: [instance(2)],
				requests: [{ connection_id: 1 } as TitleRequest],
				jellyfin_url: 'https://jf.example/web/#/details?id=abc'
			},
			connections
		);

		expect(links.map((link) => [link.kind, link.href])).toEqual([
			['seerr', 'https://seerr.example/movie/872585'],
			['radarr', 'http://radarr:7878/movie/872585'],
			['jellyfin', 'https://jf.example/web/#/details?id=abc']
		]);
	});

	it('links a series to Seerr as "tv" and to Sonarr by the name Sonarr gave it', () => {
		const links = serviceLinks(
			{
				kind: 'series',
				tmdb_id: 95396,
				instances: [instance(3, 'severance')],
				requests: [],
				jellyfin_url: null
			},
			connections
		);

		expect(links.map((link) => link.href)).toEqual([
			'https://seerr.example/tv/95396',
			'https://tv.example/sonarr/series/severance'
		]);
	});

	it('leaves out what it cannot point to', () => {
		const links = serviceLinks(
			{
				kind: 'series',
				tmdb_id: null,
				instances: [instance(3, null), instance(99, 'gone')],
				requests: [],
				jellyfin_url: null
			},
			connections
		);

		expect(links).toEqual([]);
	});
});
