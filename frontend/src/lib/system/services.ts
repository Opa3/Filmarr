import type { ConnectionKind } from '#lib/api/connections.ts';
import type { HealthLevel, ServiceReport, Space } from '#lib/api/system.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

/** The services' names: the same in every language. */
export const serviceName: Record<ConnectionKind, string> = {
	seerr: 'Seerr',
	radarr: 'Radarr',
	sonarr: 'Sonarr',
	sabnzbd: 'SABnzbd',
	qbittorrent: 'qBittorrent',
	prowlarr: 'Prowlarr',
	jellyfin: 'Jellyfin',
	bazarr: 'Bazarr',
	tdarr: 'Tdarr'
};

/** The services with a health check of their own. */
export const checkingKinds: readonly ConnectionKind[] = ['radarr', 'sonarr', 'prowlarr', 'bazarr'];

export const healthTone: Record<HealthLevel, Tone> = {
	ok: 'ok',
	notice: 'busy',
	warning: 'warn',
	error: 'danger'
};

export const healthLabel: Record<HealthLevel, MessageKey> = {
	ok: 'system.health.level.ok',
	notice: 'system.health.level.notice',
	warning: 'system.health.level.warning',
	error: 'system.health.level.error'
};

const severity: Record<HealthLevel, number> = { error: 0, warning: 1, notice: 2, ok: 3 };

/** The name a report goes by: the connection's, else the service's. */
export function reportName(report: Pick<ServiceReport, 'kind' | 'name'>): string {
	return report.name ?? serviceName[report.kind];
}

/** What the card "Meldungen der Dienste" shows. */
export interface HealthView {
	/** Services with something to say (lines or why they could not be asked), worst first. */
	speaking: ServiceReport[];
	/** Services that were asked and have nothing to report. */
	quiet: ServiceReport[];
}

export function healthView(reports: readonly ServiceReport[]): HealthView {
	const checking = reports.filter((report) => checkingKinds.includes(report.kind));
	const speaking = checking
		.filter((report) => report.error !== null || report.health.length > 0)
		.map((report) => ({
			...report,
			health: [...report.health].sort((a, b) => severity[a.level] - severity[b.level])
		}));
	const worst = (report: ServiceReport): number =>
		report.error !== null ? -1 : Math.min(...report.health.map((line) => severity[line.level]));
	speaking.sort((a, b) => worst(a) - worst(b));
	return {
		speaking,
		quiet: checking.filter((report) => report.error === null && report.health.length === 0)
	};
}

/** One line of the card "Speicherplatz". */
export interface SpaceRow {
	key: string;
	report: ServiceReport;
	space: Space;
	/** Share in use, 0 to 1; `null` when the size of the disk is unknown. */
	used: number | null;
}

export function spaceRows(reports: readonly ServiceReport[]): SpaceRow[] {
	return reports.flatMap((report) =>
		report.space.map((space, index) => ({
			key: `${report.kind}:${space.path ?? index}`,
			report,
			space,
			used: usedShare(space)
		}))
	);
}

export function usedShare(space: Pick<Space, 'free_bytes' | 'total_bytes'>): number | null {
	const { free_bytes: free, total_bytes: total } = space;
	if (free === null || total === null || total <= 0) return null;
	return Math.min(1, Math.max(0, 1 - free / total));
}

/** Download clients that could not be asked: the card "Speicherplatz" says so. */
export function silentClients(reports: readonly ServiceReport[]): ServiceReport[] {
	return reports.filter((report) => !checkingKinds.includes(report.kind) && report.error !== null);
}
