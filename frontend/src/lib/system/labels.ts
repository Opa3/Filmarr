import type { Backup, JobStatus, Schedule } from '#lib/api/system.ts';
import type { Tone } from '#lib/components/tone.ts';
import { t } from '#lib/i18n/index.svelte.ts';
import { hasMessage, type MessageKey, type Text } from '#lib/i18n/translate.ts';

export const jobStatusTone: Record<JobStatus, Tone> = {
	queued: 'muted',
	running: 'busy',
	succeeded: 'ok',
	failed: 'danger',
	cancelled: 'muted'
};

export const jobStatusLabel: Record<JobStatus, MessageKey> = {
	queued: 'system.jobStatus.queued',
	running: 'system.jobStatus.running',
	succeeded: 'system.jobStatus.succeeded',
	failed: 'system.jobStatus.failed',
	cancelled: 'system.jobStatus.cancelled'
};

/**
 * The message key that names a kind of job for a person: `job.<kind>`, for example
 * `job.system.backup`. The area that brings a job adds this key to its own message file;
 * `null` while it has none.
 */
export function jobNameKey(kind: string): MessageKey | null {
	const key = `job.${kind}`;
	return hasMessage(key) ? key : null;
}

/** Name of a kind of job. One without a name of its own keeps its kind. */
export function jobName(kind: string): string {
	const key = jobNameKey(kind);
	return key ? t(key) : kind;
}

/** Name of a recurring job: its own (`job.<name>`), else the one of its kind. */
export function scheduleName(schedule: Pick<Schedule, 'name' | 'kind'>): string {
	const key = jobNameKey(schedule.name) ?? jobNameKey(schedule.kind);
	return key ? t(key) : schedule.name;
}

/**
 * Why a backup was made, from its label (`daily`, `manual`, `uploaded`, `before-restore`,
 * `before-<revision>`). `null`: a label this page does not know, shown as it is.
 */
export function backupReason(backup: Pick<Backup, 'label'>): Text | null {
	const label = backup.label;
	if (label === 'daily') return { key: 'system.backups.label.daily' };
	if (label === 'manual') return { key: 'system.backups.label.manual' };
	if (label === 'uploaded') return { key: 'system.backups.label.uploaded' };
	if (label === 'before-restore') return { key: 'system.backups.label.beforeRestore' };
	if (label.startsWith('before-') && label.length > 'before-'.length) {
		return {
			key: 'system.backups.label.beforeMigration',
			params: { revision: label.slice('before-'.length) }
		};
	}
	return null;
}

/**
 * What a restore of this backup keeps that a person may not expect: a full backup without a
 * key leaves the key of this Filmarr in place, so secrets saved with another key stay
 * unreadable. `null`: nothing to add.
 */
export function restoreWarning(backup: Pick<Backup, 'kind' | 'has_key'>): MessageKey | null {
	return backup.kind === 'full' && !backup.has_key ? 'system.restore.noKey' : null;
}
