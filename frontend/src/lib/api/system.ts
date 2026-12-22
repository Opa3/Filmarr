import { API_BASE, ApiError, apiRequest } from './client.ts';
import type { ConnectionKind } from './connections.ts';

/** Shapes follow backend/src/filmarr/api/v1/system.py (docs/betrieb.md). */

export interface SystemStatus {
	version: string;
	db_revision: string;
	/** When this process started. Changes with every restart. */
	started_at: string;
	uptime_seconds: number;
	/** Filmarr can restart itself (`restartNow`). */
	can_restart: boolean;
	/** A backup marked to be restored at the next start. */
	pending_restore: { backup: string; requested_at: string | null } | null;
	/** A marked restore ran at this start (`error` null), or failed (then nothing changed). */
	restored: RestoreOutcome | null;
}

export interface RestoreOutcome {
	backup: string;
	/** The state before, kept as a backup to go back. */
	safety_backup: string | null;
	error: string | null;
	/** This start. */
	at: string;
}

export function getSystemStatus(
	init: { handleUnauthorized?: boolean } = {}
): Promise<SystemStatus> {
	return apiRequest<SystemStatus>('/system/status', init);
}

// --- What the services report ----------------------------------------------------------------

/** The level of a line of a service's own health check. Bazarr gives none: `warning`. */
export type HealthLevel = 'ok' | 'notice' | 'warning' | 'error';

export interface HealthLine {
	/** The service's name of the check (`UpdateCheck`) or, at Bazarr, what it is about. */
	source: string;
	level: HealthLevel;
	/** The service's own words, in its language. */
	message: string;
	/** The service's help on this check, where it names one. */
	wiki_url: string | null;
}

export interface Space {
	/** A root folder; `null` for a download client, which names no folder. */
	path: string | null;
	free_bytes: number | null;
	/** Size of the disk; unknown for qBittorrent. */
	total_bytes: number | null;
	accessible: boolean;
	/** Less free than the setting of the interventions allows. */
	low: boolean;
}

export interface ServiceReport {
	kind: ConnectionKind;
	connection_id: number | null;
	/** `null` if the stored credentials could not be read. */
	name: string | null;
	/** The service's own page about its state, or its address. */
	link: string | null;
	/** Why it could not be asked; then `health` and `space` are empty. */
	error: string | null;
	health: HealthLine[];
	space: Space[];
}

export interface ServiceReports {
	/** When the services were last asked; `null` not yet since the start. */
	read_at: string | null;
	/** A round of asking is queued or running. */
	checking: boolean;
	/** From this free space on a disk counts as low (0: never). */
	low_space_gb: number;
	services: ServiceReport[];
}

/** As the job `problems.services` read them last (every ten minutes). Asks no service. */
export function getServiceReports(): Promise<ServiceReports> {
	return apiRequest<ServiceReports>('/system/services');
}

/** Ask the services now instead of at the next round. */
export function checkServices(): Promise<{ checking: boolean }> {
	return apiRequest<{ checking: boolean }>('/system/services/check', { method: 'POST' });
}

// --- Check of the set-up ---------------------------------------------------------------------

export type SetupArea = 'connections' | 'categories' | 'paths';
export type CheckStatus = 'ok' | 'warning' | 'error' | 'skipped';

export interface SetupFinding {
	/** Stable: `connection.radarr`, `category.radarr.qbittorrent.unmatched`, `path.root.radarr`. */
	id: string;
	area: SetupArea;
	/** What the line is about. */
	subject: string;
	status: CheckStatus;
	/** A German sentence, shown as it is. */
	message: string;
	/** What to do about it. */
	hint: string | null;
	/** Page of the web UI where it can be fixed. */
	link: string | null;
	/** Names of some of the downloads or folders concerned. */
	examples: string[];
}

export interface SetupCheck {
	/** The worst result of all lines (`skipped` counts as `ok`). */
	status: Exclude<CheckStatus, 'skipped'>;
	checked_at: string;
	findings: SetupFinding[];
}

/** The result of the last check since the start, or `null`. Asks nobody. */
export function getSetupCheck(): Promise<SetupCheck | null> {
	return apiRequest<SetupCheck | null>('/system/setup-check');
}

/** Check the whole set-up now. Takes up to a minute and changes nothing. */
export function runSetupCheck(): Promise<SetupCheck> {
	return apiRequest<SetupCheck>('/system/setup-check', { method: 'POST' });
}

// --- Jobs ----------------------------------------------------------------------------------

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';

export interface Job {
	id: number;
	kind: string;
	status: JobStatus;
	attempts: number;
	max_attempts: number;
	run_at: string;
	started_at: string | null;
	finished_at: string | null;
	created_at: string;
	schedule_name: string | null;
	last_error: string | null;
	payload: Record<string, unknown>;
	result: Record<string, unknown> | null;
}

export function listJobs(
	options: { statuses?: JobStatus[]; kind?: string; limit?: number; offset?: number } = {}
): Promise<Job[]> {
	const params = new URLSearchParams();
	for (const status of options.statuses ?? []) params.append('status', status);
	if (options.kind) params.set('kind', options.kind);
	params.set('limit', String(options.limit ?? 50));
	if (options.offset) params.set('offset', String(options.offset));
	return apiRequest<Job[]>(`/system/jobs?${params}`);
}

export function retryJob(id: number): Promise<Job> {
	return apiRequest<Job>(`/system/jobs/${id}/retry`, { method: 'POST' });
}

export function cancelJob(id: number): Promise<void> {
	return apiRequest<void>(`/system/jobs/${id}/cancel`, { method: 'POST' });
}

// --- Recurring jobs ------------------------------------------------------------------------

export interface Schedule {
	name: string;
	kind: string;
	interval_seconds: number;
	enabled: boolean;
	/** `null` until the job worker has seen the schedule once. */
	next_run_at: string | null;
	last_run_at: string | null;
	/** A run is queued or running. */
	active: boolean;
}

export function listSchedules(): Promise<Schedule[]> {
	return apiRequest<Schedule[]>('/system/schedules');
}

export function setScheduleEnabled(name: string, enabled: boolean): Promise<Schedule> {
	return apiRequest<Schedule>(`/system/schedules/${encodeURIComponent(name)}`, {
		method: 'PATCH',
		json: { enabled }
	});
}

export function runSchedule(name: string): Promise<Job> {
	return apiRequest<Job>(`/system/schedules/${encodeURIComponent(name)}/run`, {
		method: 'POST'
	});
}

// --- Log -----------------------------------------------------------------------------------

export type LogLevel = 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR';

export interface LogLine {
	/** Rising since the start. */
	id: number;
	time: string;
	level: string;
	logger: string;
	message: string;
	exception: string | null;
}

export function listLogs(
	options: { level?: LogLevel; after?: number; limit?: number } = {}
): Promise<LogLine[]> {
	const params = new URLSearchParams({
		level: options.level ?? 'INFO',
		limit: String(options.limit ?? 200)
	});
	if (options.after) params.set('after', String(options.after));
	return apiRequest<LogLine[]>(`/system/logs?${params}`);
}

// --- Backups -------------------------------------------------------------------------------

export interface Backup {
	name: string;
	/** `full`: database and key (contains the credentials). `database`: copy before a migration. */
	kind: 'full' | 'database';
	/** `daily`, `manual`, `before-restore` or `before-<revision>`. */
	label: string;
	size: number;
	created_at: string;
	version: string | null;
	revision: string | null;
	has_key: boolean;
}

export function listBackups(): Promise<Backup[]> {
	return apiRequest<Backup[]>('/system/backups');
}

export function createBackup(): Promise<Backup> {
	return apiRequest<Backup>('/system/backups', { method: 'POST' });
}

export function deleteBackup(name: string): Promise<void> {
	return apiRequest<void>(`/system/backups/${encodeURIComponent(name)}`, { method: 'DELETE' });
}

/**
 * Upload a full backup (from this Filmarr or another one). The backend checks it as a restore
 * will and keeps it with the label `uploaded`; restoring it is `restoreBackup`. 422: no backup
 * or damaged, 409: written by a newer version, 413: larger than 2 GB.
 */
export function uploadBackup(file: File): Promise<Backup> {
	return apiRequest<Backup>('/system/backups/upload', {
		method: 'POST',
		body: file,
		headers: {
			'Content-Type': 'application/octet-stream',
			'X-Backup-Filename': encodeURIComponent(file.name)
		}
	});
}

/**
 * Restore the backup at the next start, before the migrations; the current state is backed
 * up first. `restart`: Filmarr restarts now if it can (`restarting` says whether it does).
 */
export function restoreBackup(
	name: string,
	restart: boolean
): Promise<{ backup: string; restarting: boolean }> {
	return apiRequest<{ backup: string; restarting: boolean }>(
		`/system/backups/${encodeURIComponent(name)}/restore?restart=${restart}`,
		{ method: 'POST' }
	);
}

/** Forget the restore marked for the next start. */
export function cancelRestore(): Promise<void> {
	return apiRequest<void>('/system/restore', { method: 'DELETE' });
}

/** Address of the file, for a link the browser downloads. */
export function backupUrl(name: string): string {
	return `${API_BASE}/system/backups/${encodeURIComponent(name)}`;
}

// --- Restart -------------------------------------------------------------------------------

/** Stop and start Filmarr again, in the same container. 409 if it cannot do that itself. */
export function restartNow(): Promise<{ restarting: boolean }> {
	return apiRequest<{ restarting: boolean }>('/system/restart', { method: 'POST' });
}

export interface WaitOptions {
	timeoutMs?: number;
	/** Between two questions. */
	pauseMs?: number;
	/** For tests. */
	status?: () => Promise<SystemStatus>;
	sleep?: (ms: number) => Promise<void>;
	now?: () => number;
}

/**
 * Wait until Filmarr is back after a restart: until it answers with another start time than
 * `startedAt`, the one from before. While it is away nothing answers, which is expected. An
 * answer "not logged in" also means it is back (the page then leads to the login). `false` if
 * it is not back in time (then the person looks at the container).
 */
export async function waitUntilBack(
	startedAt: string,
	options: WaitOptions = {}
): Promise<boolean> {
	const {
		timeoutMs = 180_000,
		pauseMs = 1_000,
		status = () => getSystemStatus({ handleUnauthorized: false }),
		sleep = (ms: number) => new Promise<void>((done) => setTimeout(done, ms)),
		now = Date.now
	} = options;
	const deadline = now() + timeoutMs;
	while (now() < deadline) {
		try {
			if ((await status()).started_at !== startedAt) return true;
		} catch (cause) {
			if (cause instanceof ApiError && cause.status === 401) return true;
		}
		await sleep(pauseMs);
	}
	return false;
}
