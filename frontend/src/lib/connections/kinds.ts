/**
 * What the page "Verbindungen" says about each kind of service and about the state of a
 * connection. The catalog itself (order, port, way of login) comes from the API.
 */
import type {
	Connection,
	ConnectionKind,
	ConnectionKindInfo,
	ConnectionState
} from '#lib/api/connections.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

export interface KindTexts {
	/** One sentence: what Filmarr needs the service for. */
	purpose: MessageKey;
	/** Where the API key (or the login) is found in the service. */
	apiKey: MessageKey;
}

export const kindTexts: Record<ConnectionKind, KindTexts> = {
	seerr: { purpose: 'connections.seerr.purpose', apiKey: 'connections.seerr.apiKey' },
	radarr: { purpose: 'connections.radarr.purpose', apiKey: 'connections.radarr.apiKey' },
	sonarr: { purpose: 'connections.sonarr.purpose', apiKey: 'connections.sonarr.apiKey' },
	sabnzbd: { purpose: 'connections.sabnzbd.purpose', apiKey: 'connections.sabnzbd.apiKey' },
	qbittorrent: {
		purpose: 'connections.qbittorrent.purpose',
		apiKey: 'connections.qbittorrent.apiKey'
	},
	prowlarr: { purpose: 'connections.prowlarr.purpose', apiKey: 'connections.prowlarr.apiKey' },
	jellyfin: { purpose: 'connections.jellyfin.purpose', apiKey: 'connections.jellyfin.apiKey' },
	bazarr: { purpose: 'connections.bazarr.purpose', apiKey: 'connections.bazarr.apiKey' },
	tdarr: { purpose: 'connections.tdarr.purpose', apiKey: 'connections.tdarr.apiKey' }
};

/** The kinds that have options (`categories`). */
export function hasCategories(info: Pick<ConnectionKindInfo, 'options'>): boolean {
	return 'categories' in (info.options.properties ?? {});
}

export interface StateView {
	label: MessageKey;
	tone: Tone;
}

const states: Record<ConnectionState, StateView> = {
	unknown: { label: 'connections.state.unknown', tone: 'busy' },
	ok: { label: 'connections.state.ok', tone: 'ok' },
	down: { label: 'connections.state.down', tone: 'danger' },
	auth_failed: { label: 'connections.state.authFailed', tone: 'danger' },
	no_adapter: { label: 'connections.state.noAdapter', tone: 'muted' }
};

/** The state of a connection as a label: a switched-off one is "abgeschaltet", whatever it was. */
export function stateView(connection: Pick<Connection, 'enabled' | 'state'>): StateView {
	if (!connection.enabled) return { label: 'connections.state.off', tone: 'muted' };
	return states[connection.state];
}

/** Switched on, and the last check did not get through. */
export function isFailing(connection: Pick<Connection, 'enabled' | 'state'>): boolean {
	return connection.enabled && (connection.state === 'down' || connection.state === 'auth_failed');
}

export interface Summary {
	/** Connections that exist. */
	total: number;
	ok: number;
	failing: number;
	/** Not checked yet, or Filmarr cannot talk to the service yet. */
	waiting: number;
	off: number;
}

/** How many connections stand, fail, wait or are switched off: the line on the overview. */
export function summarize(connections: readonly Pick<Connection, 'enabled' | 'state'>[]): Summary {
	const summary: Summary = { total: connections.length, ok: 0, failing: 0, waiting: 0, off: 0 };
	for (const connection of connections) {
		if (!connection.enabled) summary.off++;
		else if (connection.state === 'ok') summary.ok++;
		else if (isFailing(connection)) summary.failing++;
		else summary.waiting++;
	}
	return summary;
}

/** The overall tone of a summary: red as soon as one fails, green when all that run stand. */
export function summaryTone(summary: Summary): Tone {
	if (summary.failing > 0) return 'danger';
	if (summary.waiting > 0) return 'busy';
	if (summary.ok > 0) return 'ok';
	return 'muted';
}
