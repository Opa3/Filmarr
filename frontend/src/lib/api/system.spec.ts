import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './client.ts';
import {
	backupUrl,
	listJobs,
	listLogs,
	restoreBackup,
	uploadBackup,
	waitUntilBack,
	type SystemStatus
} from './system.ts';

function statusAt(startedAt: string): SystemStatus {
	return {
		version: '0.1.0',
		db_revision: '0002',
		started_at: startedAt,
		uptime_seconds: 1,
		can_restart: true,
		pending_restore: null,
		restored: null
	};
}

/** A clock that only moves when the code under test sleeps. */
function fakeTime() {
	let time = 0;
	return {
		now: () => time,
		sleep: async (ms: number) => {
			time += ms;
		}
	};
}

describe('waitUntilBack', () => {
	const before = '2026-12-09T20:00:00Z';
	const after = '2026-12-09T20:00:07Z';

	it('waits while the old process still answers and while nothing answers', async () => {
		const answers: (() => Promise<SystemStatus>)[] = [
			async () => statusAt(before),
			async () => {
				throw new ApiError(null);
			},
			async () => {
				throw new ApiError(502);
			},
			async () => statusAt(after)
		];
		const status = vi.fn(() => answers.shift()!());

		expect(await waitUntilBack(before, { status, ...fakeTime() })).toBe(true);
		expect(status).toHaveBeenCalledTimes(4);
	});

	it('takes "not logged in" for being back', async () => {
		const status = vi.fn(async () => {
			throw new ApiError(401);
		});

		expect(await waitUntilBack(before, { status, ...fakeTime() })).toBe(true);
	});

	it('gives up when the time is over', async () => {
		const status = vi.fn(async () => statusAt(before));

		const back = await waitUntilBack(before, {
			status,
			timeoutMs: 5_000,
			pauseMs: 1_000,
			...fakeTime()
		});

		expect(back).toBe(false);
		expect(status).toHaveBeenCalledTimes(5);
	});
});

describe('addresses', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('names a backup file safely', () => {
		expect(backupUrl('filmarr-backup-20261209-200000-manual.tar')).toBe(
			'/api/v1/system/backups/filmarr-backup-20261209-200000-manual.tar'
		);
		expect(backupUrl('../x y')).toBe('/api/v1/system/backups/..%2Fx%20y');
	});

	it('asks for jobs by state and for log lines after the last one seen', async () => {
		const fetchMock = vi.fn(async () => new Response('[]'));
		vi.stubGlobal('fetch', fetchMock);

		await listJobs({ statuses: ['queued', 'failed'], limit: 50, offset: 50 });
		await listLogs({ level: 'WARNING', after: 41 });

		expect(fetchMock).toHaveBeenNthCalledWith(
			1,
			'/api/v1/system/jobs?status=queued&status=failed&limit=50&offset=50',
			expect.anything()
		);
		expect(fetchMock).toHaveBeenNthCalledWith(
			2,
			'/api/v1/system/logs?level=WARNING&limit=200&after=41',
			expect.anything()
		);
	});
});

describe('restoring', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('sends the file as it is, with its name in a header', async () => {
		const fetchMock = vi.fn(
			async () =>
				new Response(JSON.stringify({ name: 'filmarr-backup-x-uploaded.tar' }), { status: 201 })
		);
		vi.stubGlobal('fetch', fetchMock);
		const file = new File([new Uint8Array([1, 2, 3])], 'Sicherung alt.tar');

		await uploadBackup(file);

		const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
		expect(url).toBe('/api/v1/system/backups/upload');
		expect(init.body).toBe(file);
		const headers = init.headers as Record<string, string>;
		expect(headers['Content-Type']).toBe('application/octet-stream');
		expect(headers['X-Backup-Filename']).toBe('Sicherung%20alt.tar');
	});

	it('marks a backup with or without a restart', async () => {
		const fetchMock = vi.fn(
			async () => new Response(JSON.stringify({ backup: 'a', restarting: true }), { status: 202 })
		);
		vi.stubGlobal('fetch', fetchMock);

		await restoreBackup('filmarr-backup-1.tar', true);

		const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
		expect(url).toBe('/api/v1/system/backups/filmarr-backup-1.tar/restore?restart=true');
		expect(init.method).toBe('POST');
	});
});
