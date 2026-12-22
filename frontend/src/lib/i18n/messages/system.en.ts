import type de from './system.de.ts';

const messages: Record<keyof typeof de, string> = {
	'system.title': 'System',
	'system.status': 'Status',
	'system.version': 'Version',
	'system.dbRevision': 'Database revision',
	'system.uptime': 'Running for',
	'system.apiDocs': 'API documentation',

	'system.restart': 'Restart now',
	'system.restart.help':
		'Stops Filmarr and starts it again in the same container. Running jobs get five seconds, and whoever is signed in stays signed in.',
	'system.restart.confirm': 'Yes, restart',
	'system.restart.keep': 'Not now',
	'system.restart.working': 'Filmarr is restarting …',
	'system.restart.timeout':
		'Filmarr is not back after three minutes. Please look at the log of the container.',
	'system.restart.unavailable': 'The way Filmarr runs here, it cannot restart itself.',

	'system.services.readAt': 'Read',
	'system.services.check': 'Check now',
	'system.services.checking': 'Checking …',
	'system.services.notYet':
		'Not read yet. Filmarr asks the services shortly after the start and then every ten minutes.',
	'system.services.connect': 'Set up connections',
	'system.services.open': 'View in {service}',
	'system.services.notAsked': 'Not reached: {reason}',

	'system.health': 'Reports of the services',
	'system.health.help':
		'What Radarr, Sonarr, Prowlarr and Bazarr report in their own health check, in their words. Filmarr asks every ten minutes.',
	'system.health.none': 'No service with a health check of its own is connected.',
	'system.health.quiet': 'Nothing to report: {services}',
	'system.health.more': 'Learn more',
	'system.health.level.ok': 'Fine',
	'system.health.level.notice': 'Notice',
	'system.health.level.warning': 'Warning',
	'system.health.level.error': 'Error',

	'system.space': 'Disk space',
	'system.space.help':
		'Free space in the root folders of Radarr and Sonarr and where the download clients write.',
	'system.space.none':
		'No service names its disk space. Radarr, Sonarr, SABnzbd and qBittorrent do once they are connected.',
	'system.space.clientFolder': 'Download folder',
	'system.space.freeOf': '{free} free of {total}',
	'system.space.free': '{free} free',
	'system.space.unknown': 'Size unknown',
	'system.space.inaccessible': 'Folder not reachable',
	'system.space.low': 'Less than {limit} GB free. The limit is under Settings → Interventions.',
	'system.space.meter': 'In use in {path} ({service})',

	'system.tasks': 'Jobs',
	'system.tasks.help':
		'What Filmarr does in the background. Recurring jobs run on their own; switched off, only on request.',
	'system.schedules': 'Recurring',
	'system.schedules.empty': 'No recurring jobs.',
	'system.schedule.name': 'Job',
	'system.schedule.every': 'Every',
	'system.schedule.last': 'Last',
	'system.schedule.next': 'Next run',
	'system.schedule.enabled': 'On',
	'system.schedule.enabledFor': 'Run {name} regularly',
	'system.schedule.actions': 'Actions',
	'system.schedule.active': 'running',
	'system.schedule.never': 'never',
	'system.schedule.off': 'switched off',
	'system.schedule.runNow': 'Run now',

	'system.jobs': 'Recent jobs',
	'system.jobs.show': 'Show',
	'system.jobs.filter.open': 'All but done',
	'system.jobs.filter.all': 'All',
	'system.jobs.filter.active': 'Waiting and running',
	'system.jobs.filter.problems': 'Failed',
	'system.jobs.empty': 'No jobs.',
	'system.jobs.attempts': 'Attempt {attempts} of {max}',
	'system.jobs.finished': 'finished {when}',
	'system.jobs.started': 'started {when}',
	'system.jobs.runAt': 'starts {when}',
	'system.jobs.retry': 'Retry',
	'system.jobs.cancel': 'Cancel',
	'system.jobs.more': 'Load older',
	'system.jobStatus.queued': 'Waiting',
	'system.jobStatus.running': 'Running',
	'system.jobStatus.succeeded': 'Done',
	'system.jobStatus.failed': 'Failed',
	'system.jobStatus.cancelled': 'Cancelled',

	'job.system.backup': 'Daily backup',
	'job.jobs.purge': 'Clean up old jobs',

	'system.logs': 'Log',
	'system.logs.help':
		'The last 2000 lines since the start, secrets masked. The full log is in “docker logs filmarr”.',
	'system.logs.minLevel': 'From',
	'system.logs.level.error': 'Error',
	'system.logs.level.warning': 'Warning',
	'system.logs.level.info': 'Info',
	'system.logs.level.debug': 'Debug',
	'system.logs.follow': 'Follow',
	'system.logs.empty': 'No lines.',
	'system.logs.exception': 'Error details',

	'system.backups': 'Backups',
	'system.backups.help':
		'Stored in /config/backups. A full backup contains the key and so all credentials: only admins can download it, and it must not get into other hands.',
	'system.backups.restoreHelp':
		'Restoring replaces the whole state of Filmarr, the current one is backed up first. To move, download the backup here, then upload and restore it in the new Filmarr.',
	'system.backups.upload': 'Upload backup',
	'system.backups.uploading': 'Checking …',
	'system.backups.uploaded': 'Uploaded and checked.',
	'system.backups.create': 'Back up now',
	'system.backups.empty': 'No backup yet.',
	'system.backups.kind.full': 'Full',
	'system.backups.kind.database': 'Database only',
	'system.backups.label.daily': 'Daily',
	'system.backups.label.manual': 'Manual',
	'system.backups.label.uploaded': 'Uploaded',
	'system.backups.label.beforeRestore': 'Before a restore',
	'system.backups.label.beforeMigration': 'Before database revision {revision}',
	'system.backups.version': 'Version {version}',
	'system.backups.download': 'Download',
	'system.backups.delete': 'Delete',
	'system.backups.deleteConfirm': 'Delete for good',
	'system.backups.deleteHint': 'The backup is gone afterwards, the key in it too.',
	'system.backups.deleteHintDatabase': 'The copy from before the migration is gone afterwards.',
	'system.backups.keep': 'Keep',

	'system.restore': 'Restore',
	'system.restore.replaces':
		'Replaces settings, connections, logins and history with the state of {when} (Filmarr {version}), the current state is backed up first, and afterwards the credentials from the backup apply.',
	'system.restore.replacesDatabase':
		'Replaces the database with the state of {when}, the key stays, and the current state is backed up first.',
	'system.restore.noKey':
		'This backup contains no key: credentials saved by another Filmarr cannot be read afterwards.',
	'system.restore.confirmRestart': 'Yes, restore and restart',
	'system.restore.confirmLater': 'Yes, restore at the next start',
	'system.restore.keep': 'Cancel',
	'system.restore.working': 'Filmarr restores the backup and restarts …',
	'system.restore.pending': '{backup} will be restored at the next start.',
	'system.restore.pendingRestart': 'Restart and restore now',
	'system.restore.pendingContainer': 'Filmarr restores it after the container restarts.',
	'system.restore.pendingCancel': 'Do not restore',
	'system.restore.done': '{backup} was restored at the last start.',
	'system.restore.safety': 'The state before is kept as {backup} among the backups.',
	'system.restore.failed':
		'{backup} could not be restored at the last start, Filmarr kept its state: {error}',

	'job.sync.fast': 'Sync: queues and downloads',
	'job.sync.medium': 'Sync: new requests, history and what is new in Jellyfin',
	'job.sync.slow': 'Sync: all titles, requests and subtitles',
	'job.sync.now': 'Sync: at once, after a message of a service'
};

export default messages;
