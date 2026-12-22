import type { ServiceReport } from '#lib/api/system.ts';
import { dictionaries } from '#lib/i18n/translate.ts';
import { describe, expect, it } from 'vitest';
import {
	healthLabel,
	healthView,
	reportName,
	silentClients,
	spaceRows,
	usedShare
} from './services.ts';

function report(patch: Partial<ServiceReport> & Pick<ServiceReport, 'kind'>): ServiceReport {
	return {
		connection_id: 1,
		name: null,
		link: null,
		error: null,
		health: [],
		space: [],
		...patch
	};
}

const notice = {
	source: 'UpdateCheck',
	level: 'notice',
	message: 'Update',
	wiki_url: null
} as const;
const error = {
	source: 'DownloadClientCheck',
	level: 'error',
	message: 'No SAB',
	wiki_url: null
} as const;
const warning = {
	source: '/movies',
	level: 'warning',
	message: 'No access',
	wiki_url: null
} as const;

describe('healthView', () => {
	it('puts the worst first and names those with nothing to say', () => {
		const view = healthView([
			report({ kind: 'radarr', health: [notice] }),
			report({ kind: 'sonarr' }),
			report({ kind: 'bazarr', health: [warning] }),
			report({ kind: 'prowlarr', health: [notice, error] }),
			report({ kind: 'sabnzbd', error: 'refused' })
		]);

		expect(view.speaking.map((item) => item.kind)).toEqual(['prowlarr', 'bazarr', 'radarr']);
		expect(view.speaking[0].health.map((line) => line.level)).toEqual(['error', 'notice']);
		expect(view.quiet.map((item) => item.kind)).toEqual(['sonarr']);
	});

	it('shows a service that could not be asked before any line', () => {
		const view = healthView([
			report({ kind: 'radarr', health: [error] }),
			report({ kind: 'sonarr', error: 'Sonarr: connection refused' })
		]);

		expect(view.speaking.map((item) => item.kind)).toEqual(['sonarr', 'radarr']);
		expect(view.quiet).toEqual([]);
	});
});

describe('space', () => {
	it('is a share in use only when the size is known', () => {
		expect(usedShare({ free_bytes: 25, total_bytes: 100 })).toBe(0.75);
		expect(usedShare({ free_bytes: 25, total_bytes: null })).toBeNull();
		expect(usedShare({ free_bytes: null, total_bytes: 100 })).toBeNull();
		expect(usedShare({ free_bytes: 200, total_bytes: 100 })).toBe(0);
	});

	it('gives a row per folder and per download client', () => {
		const space = { accessible: true, low: false, free_bytes: 1, total_bytes: 4 };
		const rows = spaceRows([
			report({
				kind: 'radarr',
				space: [
					{ ...space, path: '/movies' },
					{ ...space, path: '/4k' }
				]
			}),
			report({ kind: 'sabnzbd', space: [{ ...space, path: null }] })
		]);

		expect(rows.map((row) => row.key)).toEqual(['radarr:/movies', 'radarr:/4k', 'sabnzbd:0']);
		expect(rows[0].used).toBe(0.75);
	});

	it('names the download clients that could not be asked', () => {
		const silent = silentClients([
			report({ kind: 'radarr', error: 'down' }),
			report({ kind: 'qbittorrent', error: 'down' })
		]);

		expect(silent.map((item) => item.kind)).toEqual(['qbittorrent']);
	});
});

it('names a report by its connection, else by the service', () => {
	expect(reportName({ kind: 'qbittorrent', name: null })).toBe('qBittorrent');
	expect(reportName({ kind: 'radarr', name: 'Radarr 4K' })).toBe('Radarr 4K');
});

it('has a label for every level in both languages', () => {
	for (const key of Object.values(healthLabel)) {
		expect(dictionaries.de[key], key).toBeTruthy();
		expect(dictionaries.en[key], key).toBeTruthy();
	}
});
