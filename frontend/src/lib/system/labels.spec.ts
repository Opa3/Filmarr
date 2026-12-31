import { i18n } from '#lib/i18n/index.svelte.ts';
import { dictionaries } from '#lib/i18n/translate.ts';
import { beforeEach, describe, expect, it } from 'vitest';
import { backupReason, jobName, jobNameKey, restoreWarning, scheduleName } from './labels.ts';

beforeEach(() => {
	i18n.locale = 'de';
});

describe('jobNameKey', () => {
	it('is `job.<kind>` for a kind that has a name', () => {
		expect(jobNameKey('system.backup')).toBe('job.system.backup');
	});

	it('is null for a kind nobody has named yet', () => {
		expect(jobNameKey('sync.radarr')).toBeNull();
	});

	it('finds a name for every job of the backend', () => {
		// Every kind registered in backend/src/filmarr/jobs/handlers/.
		const kinds = [
			'ai.advise',
			'ai.purge_calls',
			'ai.suggest',
			'connections.check',
			'jobs.purge',
			'notify.collect',
			'notify.send',
			'notify.summary',
			'playback.hook',
			'playback.purge',
			'playback.watch',
			'problems.detect',
			'problems.reports',
			'problems.scan',
			'problems.services',
			'quality.sync',
			'stats.sample',
			'subtitles.recheck',
			'sync.fast',
			'sync.medium',
			'sync.now',
			'sync.slow',
			'system.backup'
		];
		for (const kind of kinds) {
			const key = jobNameKey(kind);
			expect(key, kind).not.toBeNull();
			if (!key) continue;
			expect(dictionaries.de[key], kind).toBeTruthy();
			expect(dictionaries.en[key], kind).toBeTruthy();
		}
	});
});

describe('jobName', () => {
	it('is the name in the language of the page', () => {
		expect(jobName('system.backup')).toBe('Tägliche Sicherung');

		i18n.locale = 'en';
		expect(jobName('system.backup')).toBe('Daily backup');
	});

	it('is the kind itself where it has no name', () => {
		expect(jobName('sync.radarr')).toBe('sync.radarr');
	});
});

describe('scheduleName', () => {
	it('prefers a name of the recurring job itself', () => {
		expect(scheduleName({ name: 'jobs.purge', kind: 'system.backup' })).toBe(
			'Alte Aufgaben aufräumen'
		);
	});

	it('takes the name of the kind otherwise', () => {
		expect(scheduleName({ name: 'backup.nightly', kind: 'system.backup' })).toBe(
			'Tägliche Sicherung'
		);
	});

	it('shows the name of the recurring job where nothing is named', () => {
		expect(scheduleName({ name: 'sync.radarr.full', kind: 'sync.radarr' })).toBe(
			'sync.radarr.full'
		);
	});
});

describe('backupReason', () => {
	it('names why a backup was made', () => {
		expect(backupReason({ label: 'daily' })).toEqual({ key: 'system.backups.label.daily' });
		expect(backupReason({ label: 'manual' })).toEqual({ key: 'system.backups.label.manual' });
		expect(backupReason({ label: 'uploaded' })).toEqual({ key: 'system.backups.label.uploaded' });
		expect(backupReason({ label: 'before-restore' })).toEqual({
			key: 'system.backups.label.beforeRestore'
		});
	});

	it('names the database revision of a copy made before a migration', () => {
		expect(backupReason({ label: 'before-0003' })).toEqual({
			key: 'system.backups.label.beforeMigration',
			params: { revision: '0003' }
		});
	});

	it('leaves a label it does not know to the page', () => {
		expect(backupReason({ label: 'weekly' })).toBeNull();
		expect(backupReason({ label: 'before-' })).toBeNull();
		expect(backupReason({ label: '' })).toBeNull();
	});
});

describe('restoreWarning', () => {
	it('warns about a full backup without a key', () => {
		expect(restoreWarning({ kind: 'full', has_key: false })).toBe('system.restore.noKey');
	});

	it('has nothing to add where the key comes along or stays', () => {
		expect(restoreWarning({ kind: 'full', has_key: true })).toBeNull();
		expect(restoreWarning({ kind: 'database', has_key: false })).toBeNull();
	});
});
