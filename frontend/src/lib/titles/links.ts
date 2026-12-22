/**
 * Links from a title into the services: Seerr, Radarr or Sonarr, Jellyfin. The address of a
 * service is its `link_url` (the public address of the connection, otherwise the one Filmarr
 * uses); the paths are those of the services' own web pages.
 */
import type { Connection, ConnectionKind } from '#lib/api/connections.ts';
import type { TitleDetail } from '#lib/api/titles.ts';

export interface ServiceLink {
	kind: ConnectionKind;
	/** The name of the connection, as the person gave it. */
	name: string;
	href: string;
}

function join(base: string, path: string): string {
	return `${base.replace(/\/+$/, '')}${path}`;
}

function byId(connections: readonly Connection[], id: number): Connection | undefined {
	return connections.find((connection) => connection.id === id);
}

/** In the order of the track: Seerr, Radarr or Sonarr, Jellyfin. */
export function serviceLinks(
	title: Pick<TitleDetail, 'kind' | 'tmdb_id' | 'instances' | 'requests' | 'jellyfin_url'>,
	connections: readonly Connection[]
): ServiceLink[] {
	const links: ServiceLink[] = [];

	const seerr =
		(title.requests[0] && byId(connections, title.requests[0].connection_id)) ??
		connections.find((connection) => connection.kind === 'seerr' && connection.enabled);
	if (seerr && title.tmdb_id !== null) {
		const path = title.kind === 'movie' ? `/movie/${title.tmdb_id}` : `/tv/${title.tmdb_id}`;
		links.push({ kind: 'seerr', name: seerr.name, href: join(seerr.link_url, path) });
	}

	for (const instance of title.instances) {
		const manager = byId(connections, instance.connection_id);
		if (!manager) continue;
		// Radarr finds a film by its TMDB ID, Sonarr a series only by the name it gave it.
		if (manager.kind === 'radarr' && title.tmdb_id !== null) {
			links.push({
				kind: 'radarr',
				name: manager.name,
				href: join(manager.link_url, `/movie/${title.tmdb_id}`)
			});
		} else if (manager.kind === 'sonarr' && instance.slug) {
			links.push({
				kind: 'sonarr',
				name: manager.name,
				href: join(manager.link_url, `/series/${encodeURIComponent(instance.slug)}`)
			});
		}
	}

	if (title.jellyfin_url) {
		const jellyfin = connections.find((connection) => connection.kind === 'jellyfin');
		links.push({
			kind: 'jellyfin',
			name: jellyfin?.name ?? 'Jellyfin',
			href: title.jellyfin_url
		});
	}
	return links;
}
