/**
 * The page "System": state, jobs, log, backups and the restart.
 *
 * `job.<kind>` is the name of a kind of job as a person reads it, shown wherever a job or a
 * recurring job is listed. An area that brings a job adds this one key to its own message file
 * (docs/oberflaeche.md); without it the list shows the kind itself.
 */
const messages = {
	'system.title': 'System',
	'system.status': 'Status',
	'system.version': 'Version',
	'system.dbRevision': 'Datenbankstand',
	'system.uptime': 'Läuft seit',
	'system.apiDocs': 'API-Dokumentation',

	'system.restart': 'Jetzt neu starten',
	'system.restart.help':
		'Beendet Filmarr und startet es im selben Container neu. Laufende Aufgaben bekommen fünf Sekunden, wer angemeldet ist, bleibt es.',
	'system.restart.confirm': 'Ja, neu starten',
	'system.restart.keep': 'Doch nicht',
	'system.restart.working': 'Filmarr startet neu …',
	'system.restart.timeout':
		'Filmarr ist nach drei Minuten noch nicht wieder da. Bitte das Log des Containers ansehen.',
	'system.restart.unavailable':
		'So, wie Filmarr hier läuft, kann es sich nicht selbst neu starten.',

	'system.services.readAt': 'Gelesen',
	'system.services.check': 'Jetzt prüfen',
	'system.services.checking': 'Wird geprüft …',
	'system.services.notYet':
		'Noch nicht gelesen. Filmarr fragt die Dienste kurz nach dem Start und dann alle zehn Minuten.',
	'system.services.connect': 'Verbindungen einrichten',
	'system.services.open': 'In {service} ansehen',
	'system.services.notAsked': 'Nicht erreicht: {reason}',

	'system.health': 'Meldungen der Dienste',
	'system.health.help':
		'Was Radarr, Sonarr, Prowlarr und Bazarr in ihrer eigenen Prüfung melden, in ihren Worten. Filmarr fragt alle zehn Minuten nach.',
	'system.health.none': 'Kein Dienst mit eigener Prüfung ist verbunden.',
	'system.health.quiet': 'Keine Meldungen: {services}',
	'system.health.more': 'Mehr dazu',
	'system.health.level.ok': 'In Ordnung',
	'system.health.level.notice': 'Hinweis',
	'system.health.level.warning': 'Warnung',
	'system.health.level.error': 'Fehler',

	'system.space': 'Speicherplatz',
	'system.space.help':
		'Freier Platz in den Wurzelordnern von Radarr und Sonarr und dort, wo die Download-Clients schreiben.',
	'system.space.none':
		'Kein Dienst nennt Speicherplatz. Radarr, Sonarr, SABnzbd und qBittorrent tun es, sobald sie verbunden sind.',
	'system.space.clientFolder': 'Download-Ordner',
	'system.space.freeOf': '{free} frei von {total}',
	'system.space.free': '{free} frei',
	'system.space.unknown': 'Größe unbekannt',
	'system.space.inaccessible': 'Ordner nicht erreichbar',
	'system.space.low':
		'Weniger als {limit} GB frei. Die Grenze steht unter Einstellungen → Eingriffe.',
	'system.space.meter': 'Belegt in {path} ({service})',

	'system.tasks': 'Aufgaben',
	'system.tasks.help':
		'Was Filmarr im Hintergrund erledigt. Wiederkehrende Aufgaben laufen von selbst, ausgeschaltet nur auf Knopfdruck.',
	'system.schedules': 'Wiederkehrend',
	'system.schedules.empty': 'Keine wiederkehrenden Aufgaben.',
	'system.schedule.name': 'Aufgabe',
	'system.schedule.every': 'Alle',
	'system.schedule.last': 'Zuletzt',
	'system.schedule.next': 'Nächster Lauf',
	'system.schedule.enabled': 'An',
	'system.schedule.enabledFor': '{name} regelmäßig ausführen',
	'system.schedule.actions': 'Aktionen',
	'system.schedule.active': 'läuft',
	'system.schedule.never': 'noch nie',
	'system.schedule.off': 'ausgeschaltet',
	'system.schedule.runNow': 'Jetzt ausführen',

	'system.jobs': 'Letzte Aufgaben',
	'system.jobs.show': 'Zeigen',
	'system.jobs.filter.open': 'Alle außer erledigten',
	'system.jobs.filter.all': 'Alle',
	'system.jobs.filter.active': 'Wartend und laufend',
	'system.jobs.filter.problems': 'Fehlgeschlagen',
	'system.jobs.empty': 'Keine Aufgaben.',
	'system.jobs.attempts': 'Versuch {attempts} von {max}',
	'system.jobs.finished': 'beendet {when}',
	'system.jobs.started': 'gestartet {when}',
	'system.jobs.runAt': 'startet {when}',
	'system.jobs.retry': 'Wiederholen',
	'system.jobs.cancel': 'Abbrechen',
	'system.jobs.more': 'Ältere laden',
	'system.jobStatus.queued': 'Wartet',
	'system.jobStatus.running': 'Läuft',
	'system.jobStatus.succeeded': 'Erledigt',
	'system.jobStatus.failed': 'Fehlgeschlagen',
	'system.jobStatus.cancelled': 'Abgebrochen',

	'job.system.backup': 'Tägliche Sicherung',
	'job.jobs.purge': 'Alte Aufgaben aufräumen',

	'system.logs': 'Protokoll',
	'system.logs.help':
		'Die letzten 2000 Zeilen seit dem Start, Geheimnisse sind ausgeblendet. Das ganze Protokoll zeigt „docker logs filmarr“.',
	'system.logs.minLevel': 'Ab',
	'system.logs.level.error': 'Fehler',
	'system.logs.level.warning': 'Warnung',
	'system.logs.level.info': 'Info',
	'system.logs.level.debug': 'Debug',
	'system.logs.follow': 'Mitlaufen',
	'system.logs.empty': 'Keine Zeilen.',
	'system.logs.exception': 'Fehlerdetails',

	'system.backups': 'Sicherungen',
	'system.backups.help':
		'Liegen in /config/backups. Eine vollständige Sicherung enthält den Schlüssel und damit alle Zugangsdaten: herunterladen können sie nur Admins, und sie gehört nicht in fremde Hände.',
	'system.backups.restoreHelp':
		'Wiederherstellen ersetzt den ganzen Stand von Filmarr, der jetzige wird vorher gesichert. Für einen Umzug die Sicherung hier herunterladen und im neuen Filmarr hochladen und wiederherstellen.',
	'system.backups.upload': 'Sicherung hochladen',
	'system.backups.uploading': 'Wird geprüft …',
	'system.backups.uploaded': 'Hochgeladen und geprüft.',
	'system.backups.create': 'Jetzt sichern',
	'system.backups.empty': 'Noch keine Sicherung.',
	'system.backups.kind.full': 'Vollständig',
	'system.backups.kind.database': 'Nur Datenbank',
	'system.backups.label.daily': 'Täglich',
	'system.backups.label.manual': 'Von Hand',
	'system.backups.label.uploaded': 'Hochgeladen',
	'system.backups.label.beforeRestore': 'Vor einer Wiederherstellung',
	'system.backups.label.beforeMigration': 'Vor Datenbankstand {revision}',
	'system.backups.version': 'Version {version}',
	'system.backups.download': 'Herunterladen',
	'system.backups.delete': 'Löschen',
	'system.backups.deleteConfirm': 'Endgültig löschen',
	'system.backups.deleteHint': 'Die Sicherung ist danach weg, auch der Schlüssel darin.',
	'system.backups.deleteHintDatabase': 'Die Kopie von vor der Migration ist danach weg.',
	'system.backups.keep': 'Behalten',

	'system.restore': 'Wiederherstellen',
	'system.restore.replaces':
		'Ersetzt Einstellungen, Verbindungen, Anmeldungen und Verlauf durch den Stand vom {when} (Filmarr {version}), der jetzige Stand wird vorher gesichert, und danach gelten die Zugangsdaten aus der Sicherung.',
	'system.restore.replacesDatabase':
		'Ersetzt die Datenbank durch den Stand vom {when}, der Schlüssel bleibt, und der jetzige Stand wird vorher gesichert.',
	'system.restore.noKey':
		'Diese Sicherung enthält keinen Schlüssel: Zugangsdaten, die ein anderes Filmarr gespeichert hat, sind danach nicht lesbar.',
	'system.restore.confirmRestart': 'Ja, einspielen und neu starten',
	'system.restore.confirmLater': 'Ja, beim nächsten Start einspielen',
	'system.restore.keep': 'Doch nicht',
	'system.restore.working': 'Filmarr spielt die Sicherung ein und startet neu …',
	'system.restore.pending': '{backup} wird beim nächsten Start eingespielt.',
	'system.restore.pendingRestart': 'Jetzt neu starten und einspielen',
	'system.restore.pendingContainer': 'Nach einem Neustart des Containers spielt Filmarr sie ein.',
	'system.restore.pendingCancel': 'Nicht einspielen',
	'system.restore.done': 'Beim letzten Start wurde {backup} eingespielt.',
	'system.restore.safety': 'Der Stand davor liegt als {backup} bei den Sicherungen.',
	'system.restore.failed':
		'{backup} ließ sich beim letzten Start nicht einspielen, Filmarr hat seinen Stand behalten: {error}',

	'job.sync.fast': 'Abgleich: Warteschlangen und Downloads',
	'job.sync.medium': 'Abgleich: neue Anfragen, Verlauf und Neues in Jellyfin',
	'job.sync.slow': 'Abgleich: alle Titel, Anfragen und Untertitel',
	'job.sync.now': 'Abgleich: sofort, nach einer Meldung eines Dienstes'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
