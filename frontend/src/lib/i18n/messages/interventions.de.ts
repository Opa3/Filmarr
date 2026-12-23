/** Interventions: what waits for a person, and deciding about it (FP-14). */
const messages = {
	'interventions.nav': 'Eingriffe',
	'interventions.title': 'Eingriffe',
	'interventions.badge': '{count} offen',
	'interventions.count': 'Offen: {open} · zurückgestellt: {snoozed}',
	'interventions.show': 'Zeigen',
	'interventions.show.open': 'Offen',
	'interventions.show.snoozed': 'Zurückgestellt',
	'interventions.show.closed': 'Erledigt',
	'interventions.detect': 'Jetzt prüfen',
	'interventions.detect.help': 'Filmarr sieht sofort nach, statt auf die nächste Runde zu warten.',
	'interventions.detecting': 'Wird geprüft …',
	'interventions.error': 'Die Eingriffe ließen sich nicht laden.',
	'interventions.more': 'Mehr zeigen ({shown} von {total})',
	'interventions.empty.title': 'Nichts wartet auf dich',
	'interventions.empty.text':
		'Sobald etwas ohne dich nicht weitergeht, steht es hier: mit dem Grund in einem Satz und dem, was du tun kannst.',
	'interventions.empty.snoozed': 'Nichts ist zurückgestellt.',
	'interventions.empty.closed': 'Noch nichts erledigt.',

	'interventions.kind.import_blocked': 'Import hängt',
	'interventions.kind.download_failed': 'Download fehlgeschlagen',
	'interventions.kind.stalled': 'Download steht',
	'interventions.kind.not_found': 'Nichts gefunden',
	'interventions.kind.approval': 'Anfrage wartet',
	'interventions.kind.request_failed': 'Anfrage fehlgeschlagen',
	'interventions.kind.not_in_jellyfin': 'Nicht in Jellyfin',
	'interventions.kind.subtitles_missing': 'Untertitel fehlen',
	'interventions.kind.report': 'Problem gemeldet',
	'interventions.kind.service': 'Dienst gestört',

	'interventions.state.snoozed': 'Zurückgestellt bis {time}',
	'interventions.state.resolved': 'Erledigt {time}',
	'interventions.state.dismissed': 'Übergangen',
	'interventions.since': 'begann {time}',
	'interventions.working': '„{option}“ läuft, die Dienste sind dran.',
	'interventions.decidedBy': 'gewählt von {person}',
	'interventions.scan.label': 'Fortschritt des Jellyfin-Scans',
	'interventions.scan.starting': 'Jellyfin nimmt den Scan an.',
	'interventions.scan.running': 'Jellyfin scannt die Bibliotheken.',
	'interventions.scan.reading': 'Der Scan ist durch. Filmarr liest nach, was er gebracht hat.',
	'interventions.scan.missing': 'Der Scan war {time} fertig, der Titel fehlt Jellyfin weiterhin.',
	'interventions.scan.stopped': 'Der Scan wurde {time} abgebrochen oder ist fehlgeschlagen.',
	'interventions.lastError': '„{option}“ ging nicht durch: {error}',

	'interventions.option.import': 'Trotzdem importieren',
	'interventions.option.retry_import': 'Import neu versuchen',
	'interventions.option.other_release': 'Anderes Release wählen',
	'interventions.option.blocklist_search': 'Sperren und neu suchen',
	'interventions.option.remove': 'Download entfernen',
	'interventions.option.wait': 'Eine Stunde warten',
	'interventions.option.search': 'Neu suchen',
	'interventions.option.replace_file': 'Löschen und neu suchen',
	'interventions.option.pick_release': 'Treffer ansehen',
	'interventions.option.approve': 'Freigeben',
	'interventions.option.decline': 'Ablehnen',
	'interventions.option.retry_request': 'Anfrage neu übergeben',
	'interventions.option.scan_library': 'Jellyfin scannen lassen',
	'interventions.option.search_subtitles': 'Untertitel neu suchen',
	'interventions.option.pick_subtitles': 'Untertitel selbst wählen',
	'interventions.option.resolve_issue': 'Als erledigt melden',
	'interventions.option.comment': 'Antworten',
	'interventions.option.check_service': 'Verbindung prüfen',
	'interventions.option.test_indexer': 'Indexer testen',

	'interventions.hint.import':
		'Importiert die Dateien des fertigen Downloads, auch wenn Radarr oder Sonarr Bedenken haben.',
	'interventions.hint.retry_import':
		'Radarr oder Sonarr sehen sich die fertigen Downloads jetzt noch einmal an.',
	'interventions.hint.other_release':
		'Zeigt die Treffer der Suche. Ein Download des Titels, der noch läuft, wird vorher entfernt, seine Daten gelöscht und sein Release gesperrt.',
	'interventions.hint.blocklist_search':
		'Entfernt den Download samt seinen Daten, sperrt sein Release und lässt Radarr oder Sonarr ein anderes suchen.',
	'interventions.hint.remove':
		'Nimmt den Download aus der Warteschlange und aus dem Download-Programm, sonst nichts.',
	'interventions.hint.wait': 'Stellt den Eingriff für eine Stunde zurück.',
	'interventions.hint.search': 'Radarr oder Sonarr suchen jetzt noch einmal.',
	'interventions.hint.replace_file':
		'Löscht die Datei, sperrt ihr Release und lässt Radarr oder Sonarr ein anderes suchen. Vorher siehst du, was gelöscht wird.',
	'interventions.hint.pick_release':
		'Zeigt alle Treffer, auch abgelehnte, mit Grund. Du kannst einen trotzdem laden.',
	'interventions.hint.approve': 'Seerr gibt die Anfrage frei und reicht sie weiter.',
	'interventions.hint.decline': 'Seerr lehnt die Anfrage ab, der Grund steht im Verlauf.',
	'interventions.hint.retry_request': 'Seerr reicht die Anfrage noch einmal an Radarr oder Sonarr.',
	'interventions.hint.scan_library': 'Jellyfin durchsucht seine Bibliotheken nach Neuem.',
	'interventions.hint.search_subtitles': 'Bazarr sucht die fehlenden Untertitel noch einmal.',
	'interventions.hint.pick_subtitles':
		'Zeigt, was die Anbieter für den Film haben. Du lädst einen davon.',
	'interventions.hint.resolve_issue': 'Setzt die Meldung in Seerr auf erledigt.',
	'interventions.hint.comment': 'Schreibt in Seerr eine Antwort unter die Meldung.',
	'interventions.hint.check_service': 'Filmarr fragt den Dienst jetzt noch einmal.',
	'interventions.hint.test_indexer': 'Prowlarr testet den Indexer. Klappt es, ist die Sperre weg.',

	'interventions.more.label': 'Weitere Möglichkeiten für „{name}“',
	'interventions.snooze.day': 'Morgen wieder zeigen',
	'interventions.snooze.week': 'In einer Woche wieder zeigen',
	'interventions.dismiss': 'Übergehen, solange es so bleibt',
	'interventions.reopen': 'Wieder öffnen',
	'interventions.cancel': 'Abbrechen',
	'interventions.close': 'Schließen',
	'interventions.loading': 'Wird gefragt …',

	'interventions.confirm.remove': 'Der Download „{release}“ wird entfernt, seine Daten gelöscht.',
	'interventions.confirm.removeAny': 'Der Download wird entfernt, seine Daten gelöscht.',
	'interventions.confirm.removeNow': 'Jetzt entfernen',
	'interventions.confirm.blocklist_search':
		'Der Download „{release}“ wird entfernt, seine Daten gelöscht und sein Release gesperrt. Danach sucht {service} ein anderes.',
	'interventions.confirm.blocklistAny':
		'Der Download wird entfernt, seine Daten gelöscht und sein Release gesperrt. Danach wird ein anderes gesucht.',
	'interventions.confirm.blocklistNow': 'Sperren und neu suchen',

	'interventions.decline.reason': 'Grund (steht im Verlauf von Filmarr)',
	'interventions.decline.placeholder': 'Zum Beispiel: haben wir schon',
	'interventions.decline.now': 'Jetzt ablehnen',

	'interventions.comment.label': 'Antwort (steht in Seerr)',
	'interventions.comment.placeholder': 'Zum Beispiel: wird neu geladen',
	'interventions.comment.now': 'Antwort senden',

	'interventions.releases.title': 'Treffer der Suche',
	'interventions.releases.searching': 'Die Indexer werden gefragt, das dauert etwas …',
	'interventions.releases.none': 'Die Suche hat nichts gefunden.',
	'interventions.releases.replaces':
		'Vorher wird entfernt, samt Daten gelöscht und gesperrt: {releases}. Erst dann lädt das gewählte Release.',
	'interventions.releases.replacesNothing':
		'Es läuft kein Download des Titels, nichts wird ersetzt.',
	'interventions.releases.season': 'Staffel',
	'interventions.releases.seasonNumber': 'Staffel {number}',
	'interventions.releases.grab': 'Dieses laden',
	'interventions.releases.grabTitle': '„{release}“ laden',
	'interventions.releases.approved': 'würde genommen',
	'interventions.releases.rejected': 'abgelehnt',
	'interventions.releases.blocked': 'lässt sich nicht laden',
	'interventions.releases.peers': '{seeders} Seeder',
	'interventions.releases.age': '{hours} h alt',
	'interventions.releases.ageDays': '{days} Tage alt',
	'interventions.releases.score': 'Wertung {score}',
	'interventions.releases.all': 'Alle {count} zeigen',
	'interventions.releases.fewer': 'Weniger zeigen',
	'interventions.releases.searchAgain': 'Neu suchen',

	'interventions.import.title': 'Das wird importiert',
	'interventions.import.none': 'Keine Datei lässt sich importieren.',
	'interventions.import.as': 'als {target}',
	'interventions.import.skipped': 'bleibt liegen',
	'interventions.import.run': 'Diese Dateien importieren',
	'interventions.import.replaces':
		'Ersetzt die vorhandene Datei ({file}), auch wenn sie besser ist.',
	'interventions.import.replace': 'Vorhandenes ersetzen und importieren',

	'interventions.replace.file': 'Wird gelöscht',
	'interventions.replace.fileUnnamed': 'Die vorhandene Datei',
	'interventions.replace.noFile': 'Nichts, es gibt keine Datei mehr.',
	'interventions.replace.release': 'Wird gesperrt',
	'interventions.replace.alreadyBlocked': 'Steht schon auf der Sperrliste.',
	'interventions.replace.unknownRelease':
		'Nichts: {service} weiß nicht mehr, aus welchem Release die Datei stammt. Es könnte dasselbe noch einmal laden.',
	'interventions.replace.text':
		'{service} sucht danach ein anderes Release. Bis es da ist, fehlt der Titel in Jellyfin.',
	'interventions.replace.textEpisodes':
		'{service} sucht danach ein anderes Release. Bis es da ist, fehlen diese Folgen in Jellyfin.',
	'interventions.replace.textNoFile': '{service} sucht jetzt ein anderes Release.',
	'interventions.replace.now': 'Datei löschen und neu suchen',
	'interventions.replace.searchNow': 'Jetzt suchen',

	'interventions.subtitles.title': 'Untertitel der Anbieter',
	'interventions.subtitles.searching': 'Die Anbieter werden gefragt, das dauert etwas …',
	'interventions.subtitles.none': 'Die Anbieter haben nichts.',
	'interventions.subtitles.take': 'Diesen laden',
	'interventions.subtitles.score': 'Wertung {score} %',

	'interventions.done.ok': 'Erledigt: {option}',
	'interventions.done.notOk': '„{option}“ lief, aber mit schlechter Nachricht: {message}',

	'interventions.failure.unknown_problem': 'Diesen Eingriff gibt es nicht mehr.',
	'interventions.failure.closed': 'Dieser Eingriff ist schon erledigt.',
	'interventions.failure.not_offered': 'Diese Möglichkeit gibt es hier nicht mehr.',
	'interventions.failure.invalid': 'Dafür fehlt eine Auswahl oder eine Angabe.',
	'interventions.failure.expired': 'Die Trefferliste ist abgelaufen. Such bitte neu.',
	'interventions.failure.changed':
		'Inzwischen liegt dort eine andere Datei. Sieh noch einmal nach, es wurde nichts gelöscht.',
	'interventions.failure.not_allowed': 'Der Dienst lädt diesen Treffer überhaupt nicht.',
	'interventions.failure.no_connection': 'Für diesen Dienst ist keine Verbindung eingerichtet.',
	'interventions.failure.gone':
		'Das gibt es im Dienst nicht mehr, der Eingriff erledigt sich gleich.',
	'interventions.failure.nothing_to_import':
		'Im Download liegt keine Datei, die sich importieren lässt.',
	'interventions.failure.refused': 'Der Dienst sagt nein: {message}',
	'interventions.failure.decided':
		'Die Anfrage wartet nicht mehr, jemand hat sie schon entschieden.',
	'interventions.failure.csrf':
		'Seerr lässt keine Änderung von außen zu, solange sein CSRF-Schutz an ist. Schalte ihn in Seerr unter Einstellungen, Netzwerk aus oder entscheide dort.',
	'interventions.failure.auth':
		'Der Dienst lässt Filmarr nicht herein. Prüfe den API-Schlüssel in den Verbindungen.',
	'interventions.failure.unreachable': 'Der Dienst ist gerade nicht erreichbar.',
	'interventions.failure.removed':
		'Der alte Download ist mit seinen Daten gelöscht und gesperrt, das neue Release kam aber nicht an. Wähl ein anderes oder such neu.',
	'interventions.failure.fileDeleted':
		'Die Datei ist gelöscht, der Rest ging aber nicht durch. Versuch es noch einmal, damit neu gesucht wird.',
	'interventions.failure.other': 'Das ging nicht durch. Versuch es gleich noch einmal.',

	'interventions.failure.confirm_required': 'Das Entfernen von Downloads muss bestätigt werden.',

	'interventions.filter.label': 'Filter',
	'interventions.filter.kind': 'Art',
	'interventions.filter.allKinds': 'Alle Arten',
	'interventions.filter.unmatched': 'Nur unbekannte Downloads',
	'interventions.filter.unmatched.help':
		'Downloads, die Radarr oder Sonarr keinem Film und keiner Serie zuordnen können, zum Beispiel weil sie von einer anderen App stammen.',
	'interventions.filter.reset': 'Filter aufheben',
	'interventions.empty.filtered':
		'Mit diesem Filter wartet nichts. Hebe ihn auf, um alles zu sehen.',

	'interventions.select.all': 'Alle sichtbaren auswählen',
	'interventions.select.everything': 'Alle {total} auswählen',
	'interventions.select.loading': 'Wird geladen …',
	'interventions.select.one': '„{name}“ auswählen',

	'interventions.bulk.region': 'Auswahl bearbeiten',
	'interventions.bulk.selected': 'Ausgewählt: {count}',
	'interventions.bulk.clear': 'Auswahl aufheben',
	'interventions.bulk.stop': 'Anhalten',
	'interventions.bulk.running': '„{action}“ läuft: {handled} von {total}',
	'interventions.bulk.confirm.remove':
		'Diese Downloads werden aus Radarr oder Sonarr und aus dem Download-Programm entfernt, ihre Daten gelöscht. Betroffen: {count}.',
	'interventions.bulk.confirm.blocklist_search':
		'Diese Downloads werden entfernt, ihre Daten gelöscht und ihre Releases gesperrt, danach suchen Radarr und Sonarr jeweils ein anderes. Betroffen: {count}.',
	'interventions.bulk.confirm.others': 'und weitere: {count}',
	'interventions.bulk.confirm.unmatched':
		'Darunter Downloads ohne Titel: {count}. Radarr und Sonarr können sie keinem Film und keiner Serie zuordnen, es können Downloads einer anderen App sein, etwa Hörbücher von AudioARR. Ich habe geprüft: keiner davon gehört zu einer anderen App.',
	'interventions.bulk.confirm.now': 'Jetzt ausführen: {action} ({count})',
	'interventions.bulk.report': 'Fertig: „{action}“ ging bei {done} durch.',
	'interventions.bulk.notOk': 'Mit schlechter Nachricht: {names}',
	'interventions.bulk.failed': 'Nicht erledigt: {count}. Sie bleiben ausgewählt.',

	'interventions.event.problem.opened': 'Eingriff nötig',
	'interventions.event.problem.reopened': 'Eingriff wieder offen',
	'interventions.event.problem.resolved': 'Eingriff erledigt, die Ursache ist weg',
	'interventions.event.problem.snoozed': 'Eingriff zurückgestellt',
	'interventions.event.problem.dismissed': 'Eingriff übergangen',
	'interventions.event.problem.healed': 'Hängender Download ersetzt',
	'interventions.event.action.import_started': 'Import von Hand gestartet',
	'interventions.event.action.import_retried': 'Import neu versucht',
	'interventions.event.action.release_grabbed': 'Release von Hand gewählt',
	'interventions.event.action.download_removed': 'Download entfernt',
	'interventions.event.action.search_started': 'Suche gestartet',
	'interventions.event.action.file_replaced': 'Datei gelöscht, ein anderes Release wird gesucht',
	'interventions.event.action.file_replaced.failed':
		'Datei gelöscht, ein anderes Release zu suchen schlug fehl',
	'interventions.event.action.release_unblocked': 'Release wieder freigegeben',
	'interventions.event.action.library_scanned': 'Jellyfin scannt die Bibliothek',
	'interventions.event.action.subtitles_searched': 'Untertitel neu gesucht',
	'interventions.event.action.subtitle_downloaded': 'Untertitel von Hand geladen',
	'interventions.event.action.indexer_tested': 'Indexer getestet',
	'interventions.event.action.issue_commented': 'Auf eine Problemmeldung geantwortet',
	'interventions.event.action.issue_resolved': 'Problemmeldung als erledigt markiert',
	'interventions.event.action.request_retried': 'Anfrage neu übergeben',
	'interventions.event.action.request_approved': 'Anfrage freigegeben',
	'interventions.event.action.request_declined': 'Anfrage abgelehnt',
	'interventions.event.action.title_deleted': 'Aus {service} entfernt, die Dateien blieben',
	'interventions.event.action.title_deleted.files': 'Aus {service} gelöscht, samt Dateien',
	'interventions.event.action.seasons_deleted':
		'Staffel {seasons} samt Dateien gelöscht, Sonarr überwacht sie nicht mehr',
	'interventions.event.action.seasons_deleted.failed':
		'Staffel {seasons} nicht mehr überwacht, die Dateien zu löschen schlug fehl',

	'interventions.block.title': 'Eingriff nötig',
	'interventions.block.all': 'Alle Eingriffe ({count})',
	'interventions.block.more': 'und {count} weitere',

	'interventions.settings.title': 'Eingriffe',
	'interventions.settings.text': 'Ab wann Filmarr etwas als Eingriff meldet.',
	'interventions.settings.tab': 'Eingriffe',
	'interventions.settings.stalled': 'Download steht seit (Minuten)',
	'interventions.settings.stalled.hint':
		'Ein Download ohne Daten oder ohne Fortschritt wird nach dieser Zeit zum Eingriff.',
	'interventions.settings.notFound': 'Nichts gefunden nach (Stunden)',
	'interventions.settings.notFound.hint':
		'Eine freigegebene Anfrage ohne Release wird nach dieser Zeit zum Eingriff.',
	'interventions.settings.notInJellyfin': 'Nicht in Jellyfin nach (Minuten)',
	'interventions.settings.notInJellyfin.hint':
		'Ein importierter Titel, den Jellyfin nicht zeigt, wird nach dieser Zeit zum Eingriff.',
	'interventions.subtitles.open': 'Betroffene Titel auf der Seite „Untertitel“',
	'interventions.settings.subtitles': 'Untertitel fehlen seit (Stunden)',
	'interventions.settings.subtitles.hint':
		'Findet Bazarr so lange keine Untertitel, wird es zu einem Eingriff für alle betroffenen Titel zusammen. 0: nie.',
	'interventions.settings.disk': 'Mindestens frei (GB)',
	'interventions.settings.disk.hint':
		'Hat ein Stammordner von Radarr oder Sonarr weniger Platz, wird es zum Eingriff. 0: nie.',
	'interventions.settings.heal.heading': 'Hängende Downloads',
	'interventions.settings.heal': 'Hängende Downloads selbst ersetzen',
	'interventions.settings.heal.hint':
		'Steht ein Download zu lange, entfernt Filmarr ihn samt seinen Daten, sperrt das Release und lässt Radarr oder Sonarr ein anderes suchen. Du bekommst eine Meldung. Aus, bis du es einschaltest.',
	'interventions.settings.healAfter': 'Ersetzen nach (Stunden)',
	'interventions.settings.healAfter.hint':
		'So lange muss ein Download ohne Fortschritt stehen, gerechnet ab dem Eingriff „Download steht“. Nach einem Ausfall eines Download-Clients beginnt die Zeit neu.',

	'job.problems.detect': 'Eingriffe erkennen',
	'job.problems.services': 'Eingriffe: die Dienste befragen',
	'job.problems.scan': 'Den Scan von Jellyfin verfolgen',
	'job.problems.reports': 'Gemeldete Probleme aus Seerr lesen'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
