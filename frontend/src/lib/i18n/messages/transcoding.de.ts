/** „Verkleinern“: große Dateien mit Tdarr kleiner rechnen (docs/verkleinern.md). */
const messages = {
	'transcoding.nav': 'Verkleinern',
	'transcoding.tab': 'Verkleinern',
	'transcoding.title': 'Verkleinern',
	'transcoding.intro': 'Alles über {resolution}p wird mit Tdarr verkleinert.',
	'transcoding.introLarge':
		'Alles über {resolution}p und alles ab {limit} GB pro Stunde wird mit Tdarr verkleinert.',
	'transcoding.settingsLink': 'Einstellungen',
	'transcoding.off.title': 'Verkleinern ist ausgeschaltet',
	'transcoding.off.text':
		'Unter Einstellungen → Verkleinern schaltest du es ein. Vorher braucht Filmarr eine Verbindung zu Tdarr.',
	'transcoding.off.action': 'Zu den Einstellungen',
	'transcoding.scan': 'Dateien neu einlesen',
	'transcoding.scanning': 'Liest ein …',
	'transcoding.checked': 'Zuletzt geprüft {when}.',

	'transcoding.state.title': 'Stand',
	'transcoding.state.running': 'Tdarr verkleinert gerade.',
	'transcoding.waiting.no_tdarr': 'Tdarr ist nicht verbunden.',
	'transcoding.waiting.unreachable': 'Ein Dienst ist nicht erreichbar.',
	'transcoding.waiting.credentials':
		'Die gespeicherten Zugangsdaten eines Dienstes lassen sich nicht lesen.',
	'transcoding.waiting.streaming':
		'Jemand schaut gerade. Es geht weiter, sobald niemand mehr schaut.',
	'transcoding.waiting.jellyfin':
		'Filmarr kann nicht sehen, ob jemand schaut: Jellyfin ist nicht verbunden oder antwortet nicht.',
	'transcoding.waiting.window': 'Die vorhandenen Dateien warten auf das Zeitfenster.',
	'transcoding.waiting.seeding':
		'Die übrigen Dateien warten, bis ihre Torrents lange genug geseedet haben.',
	'transcoding.waiting.no_qbittorrent':
		'Dateien aus Torrents warten: qBittorrent ist nicht verbunden.',
	'transcoding.waiting.auto_accept':
		'In Tdarr ist „Auto accept successful transcodes“ an. Schalte es aus, sonst ersetzt Tdarr das Original, bevor Filmarr geprüft hat.',
	'transcoding.waiting.tdarr_paused': 'Tdarr ist pausiert.',
	'transcoding.waiting.manual': 'Die Automatik ist aus: Filmarr verkleinert nur, was du auswählst.',
	'transcoding.waiting.nothing': 'Gerade gibt es nichts zu verkleinern.',
	'transcoding.waiting.connections': 'Zu den Verbindungen',

	'transcoding.summary.open': 'Noch offen',
	'transcoding.summary.openValue': '{count} ({size})',
	'transcoding.summary.saved': 'Gespart',
	'transcoding.summary.done': 'Verkleinert',
	'transcoding.summary.excluded': 'Ausgenommen',

	'transcoding.active.title': 'Läuft gerade',
	'transcoding.active.eta': 'Restzeit {eta}',
	'transcoding.active.encoder': 'Encoder: {encoder}',

	'transcoding.view': 'Ansicht',
	'transcoding.view.overview': 'Übersicht',
	'transcoding.view.stats': 'Statistik',

	'transcoding.stats.films': 'Filme',
	'transcoding.stats.episodes': 'Serien',
	'transcoding.stats.error': 'Die Statistik lässt sich gerade nicht laden.',
	'transcoding.stats.empty.title': 'Noch nichts verkleinert',
	'transcoding.stats.empty.text':
		'Sobald die erste Datei fertig ist, siehst du hier, wie viel Platz das bringt.',
	'transcoding.stats.saved': 'Insgesamt gespart',
	'transcoding.stats.room': 'Platz für weitere Filme: etwa {count}',
	'transcoding.stats.since': 'Seit {date}',
	'transcoding.stats.smaller': 'Im Schnitt kleiner',
	'transcoding.stats.sizes': 'Von {before} auf {after}',
	'transcoding.stats.perFilm': 'Gespart pro Film',
	'transcoding.stats.filmCount': 'Verkleinerte Filme: {count}',
	'transcoding.stats.perEpisode': 'Gespart pro Folge',
	'transcoding.stats.episodeCount': 'Verkleinerte Folgen: {count}',
	'transcoding.stats.expected': 'Noch möglich',
	'transcoding.stats.openCount': 'Schätzung, offene Dateien: {count}',
	'transcoding.stats.timePerFilm': 'Dauer pro Film',
	'transcoding.stats.timePerEpisode': 'Dauer pro Folge',
	'transcoding.stats.speed': '{speed}× so schnell wie Abspielen',
	'transcoding.stats.gpu': 'Mit Grafikkarte',
	'transcoding.stats.gpuValue': '{gpu} von {total}',
	'transcoding.stats.gpuAll': 'Keine lief auf dem Prozessor',
	'transcoding.stats.gpuRest': 'Der Rest lief auf dem Prozessor',
	'transcoding.stats.history': 'Verlauf',
	'transcoding.stats.mode': 'Darstellung',
	'transcoding.stats.mode.days': 'Je Tag',
	'transcoding.stats.mode.weeks': 'Je Woche',
	'transcoding.stats.mode.months': 'Je Monat',
	'transcoding.stats.mode.total': 'Zusammengezählt',
	'transcoding.stats.chart.days': 'Gespart je Tag',
	'transcoding.stats.chart.weeks': 'Gespart je Woche',
	'transcoding.stats.chart.months': 'Gespart je Monat',
	'transcoding.stats.chart.total': 'Gespart insgesamt',
	'transcoding.stats.largest': 'Größte Ersparnis',
	'transcoding.stats.fromTo': '{before} → {after} (−{share})',

	'transcoding.list.title': 'Dateien',
	'transcoding.group': 'Welche Dateien',
	'transcoding.group.open': 'Offen',
	'transcoding.group.done': 'Fertig',
	'transcoding.group.left': 'Ausgelassen',
	'transcoding.empty.reading': 'Filmarr liest die Dateien von Radarr und Sonarr noch ein.',
	'transcoding.empty.open': 'Keine Datei ist größer als {resolution}p.',
	'transcoding.empty.openLarge':
		'Keine Datei ist größer als {resolution}p, keine braucht {limit} GB pro Stunde oder mehr.',
	'transcoding.empty.rest': 'Außer dem, was gerade läuft, ist nichts offen.',
	'transcoding.empty.done': 'Noch ist nichts verkleinert.',
	'transcoding.empty.left': 'Keine Datei wurde ausgelassen oder ist fehlgeschlagen.',
	'transcoding.more': 'Mehr laden',

	'transcoding.item.waiting': 'Wartet',
	'transcoding.item.seeding': 'Seedet noch',
	'transcoding.item.running': 'Läuft',
	'transcoding.item.replacing': 'Wird ersetzt',
	'transcoding.item.done': 'Verkleinert',
	'transcoding.item.skipped': 'Bleibt so',
	'transcoding.item.failed': 'Fehlgeschlagen',
	'transcoding.item.excluded': 'Ausgenommen',
	'transcoding.item.requested': 'Als Nächstes',
	'transcoding.item.saved': '{size} gespart',
	'transcoding.item.until': 'Der Torrent seedet noch bis {when}.',

	'transcoding.reason.streaming': 'Unterbrochen, weil jemand schaut. Fängt später neu an.',
	'transcoding.reason.connection_off': 'Die Verbindung ist abgeschaltet.',
	'transcoding.reason.excluded': 'Abgebrochen, weil der Titel ausgenommen ist.',
	'transcoding.reason.switched_off': 'Abgebrochen, weil das Verkleinern ausgeschaltet wurde.',
	'transcoding.reason.queued': 'In Tdarr eingereiht.',
	'transcoding.reason.manager': 'Wartet auf Radarr oder Sonarr.',
	'transcoding.reason.held':
		'Fertig umgerechnet. Das Original wird ersetzt, sobald niemand mehr schaut.',
	'transcoding.reason.seeding': 'Der Torrent muss noch seeden.',
	'transcoding.reason.no_qbittorrent':
		'qBittorrent ist nicht verbunden, die Seedzeit ist unbekannt.',
	'transcoding.reason.small_enough': 'Ist schon klein genug.',
	'transcoding.reason.dolby_vision':
		'Dolby Vision ohne HDR10: Die Farben kämen beim Umrechnen falsch heraus.',
	'transcoding.reason.no_video': 'In der Datei ist kein Video.',
	'transcoding.reason.bigger': 'Die neue Datei wäre größer als das Original.',
	'transcoding.reason.not_found': 'Tdarr findet die Datei nicht. Stimmen die Pfade?',
	'transcoding.reason.outside_root': 'Die Datei liegt in keinem Medienordner.',
	'transcoding.reason.tdarr_error': 'Tdarr meldet einen Fehler.',
	'transcoding.reason.cancelled': 'In Tdarr abgebrochen.',
	'transcoding.reason.no_encoder': 'Kein Encoder hat funktioniert.',
	'transcoding.reason.no_result': 'Tdarr hat kein Ergebnis geliefert.',
	'transcoding.reason.duration': 'Die neue Datei war anders lang als das Original.',
	'transcoding.reason.too_large': 'Die neue Datei war noch zu groß.',
	'transcoding.reason.too_small': 'Die neue Datei war zu klein geraten.',
	'transcoding.reason.codec': 'Die neue Datei hatte nicht das gewählte Videoformat.',
	'transcoding.reason.audio_lost': 'In der neuen Datei fehlten Tonspuren.',
	'transcoding.reason.hdr': 'HDR wurde nicht umgerechnet.',
	'transcoding.reason.replace': 'Das Original ließ sich nicht ersetzen.',
	'transcoding.reason.manager_failed': 'Radarr oder Sonarr haben nicht geantwortet.',

	'transcoding.action.convert': 'Jetzt verkleinern',
	'transcoding.action.retry': 'Noch einmal versuchen',
	'transcoding.action.convert.hint':
		'Sobald niemand schaut. Zeitfenster und Seedzeit zählen dann nicht.',
	'transcoding.action.exclude': 'Nie verkleinern',
	'transcoding.action.include': 'Wieder verkleinern lassen',
	'transcoding.action.failed': 'Das hat nicht geklappt.',
	'transcoding.error.disabled': 'Das Verkleinern ist ausgeschaltet.',
	'transcoding.error.unreachable': 'Ein Dienst ließ sich nicht fragen: {reason}',

	'transcoding.card.title': 'Verkleinern',
	'transcoding.card.text': 'Dateien dieses Titels, die sich verkleinern lassen.',
	'transcoding.card.none': 'Bei diesem Titel gibt es nichts zu verkleinern.',
	'transcoding.card.excluded': 'Dieser Titel wird nie verkleinert.',
	'transcoding.card.convert': 'Alle jetzt verkleinern',
	'transcoding.card.all': 'Alle Dateien ansehen',

	'transcoding.settings.title': 'Verkleinern',
	'transcoding.settings.text':
		'Große Filme und Serien mit Tdarr kleiner rechnen, um Platz zu sparen. Das Original wird erst gelöscht, wenn die neue Datei geprüft ist. Trag zuerst unter Verbindungen Tdarr ein.',
	'transcoding.settings.enabled': 'Verkleinern einschalten',
	'transcoding.settings.enabled.hint':
		'An: Filmarr verkleinert, was du auf der Titelseite oder unter „Verkleinern“ auswählst. Von selbst erst, wenn du unten die Automatik einschaltest. So probierst du es zuerst an ein paar Filmen aus.',
	'transcoding.settings.automatic': 'Automatik',
	'transcoding.settings.automaticNew': 'Neue Downloads von selbst verkleinern',
	'transcoding.settings.automaticNew.hint':
		'Was ab jetzt dazukommt: aus dem Usenet gleich nach dem Import, aus Torrents nach der Seedzeit.',
	'transcoding.settings.automaticExisting': 'Vorhandene Dateien von selbst verkleinern',
	'transcoding.settings.automaticExisting.hint':
		'Alles, was schon da ist, die größten zuerst. Am besten erst einschalten, wenn die ersten Ergebnisse gut aussehen.',
	'transcoding.settings.movies': 'Die Automatik verkleinert Filme',
	'transcoding.settings.series': 'Die Automatik verkleinert Serien',
	'transcoding.settings.format': 'Zielformat',
	'transcoding.settings.resolution': 'Höchste Auflösung',
	'transcoding.settings.resolution.hint':
		'Was größer ist, wird auf diese Auflösung verkleinert. Radarr und Sonarr laden den Titel danach nicht wieder größer.',
	'transcoding.settings.large': 'Auch große Dateien verkleinern',
	'transcoding.settings.large.hint':
		'Auch Dateien, die nicht über der höchsten Auflösung liegen, aber viel Platz brauchen, zum Beispiel ein 1080p-Remux. Die Auflösung bleibt. Schon Verkleinertes wird nicht noch einmal umgerechnet.',
	'transcoding.settings.largeFrom': 'Ab wie viel GB pro Stunde',
	'transcoding.settings.largeFrom.hint':
		'Ein 1080p-Remux braucht oft über 10 GB pro Stunde, ein üblicher 1080p-Download 2 bis 5 GB.',
	'transcoding.resolution.720': '720p (HD)',
	'transcoding.resolution.1080': '1080p (Full HD)',
	'transcoding.settings.videoCodec': 'Video',
	'transcoding.settings.videoCodec.hint':
		'H.264 spielt jeder Browser ab. H.265 ist kleiner, muss aber auf manchen Geräten beim Abspielen umgewandelt werden.',
	'transcoding.codec.h264': 'H.264 (spielt überall)',
	'transcoding.codec.h265': 'H.265 (kleiner)',
	'transcoding.settings.audio': 'Ton',
	'transcoding.settings.audio.hint':
		'AAC spielt jeder Browser ab. Unverändert: Die Tonspuren bleiben, wie sie sind.',
	'transcoding.audio.aac': 'In AAC umwandeln',
	'transcoding.audio.copy': 'Unverändert lassen',
	'transcoding.settings.container': 'Dateiformat',
	'transcoding.settings.container.hint':
		'MP4 spielt im Browser ohne Umpacken. Hat eine Datei Bild-Untertitel (PGS) oder gestaltete Untertitel (ASS), bleibt sie MKV, damit nichts verloren geht.',
	'transcoding.container.keep': 'Behalten (MP4 bleibt MP4, sonst MKV)',
	'transcoding.container.mp4': 'MP4',
	'transcoding.settings.quality': 'Qualität',
	'transcoding.settings.quality.hint':
		'Ein Film von zwei Stunden wird in 1080p mit H.264 etwa 8 GB (Hoch), 5 GB (Mittel) oder 3 GB (Klein) groß, mit H.265 oder 720p kleiner.',
	'transcoding.quality.high': 'Hoch',
	'transcoding.quality.medium': 'Mittel',
	'transcoding.quality.small': 'Klein',
	'transcoding.settings.keepHdr': 'HDR behalten',
	'transcoding.settings.keepHdr.hint':
		'Aus: HDR-Filme werden zu SDR. Das sieht auf jedem Bildschirm richtig aus.',
	'transcoding.settings.torrents': 'Torrents',
	'transcoding.settings.seedHours': 'Seedzeit vor dem Verkleinern (Stunden)',
	'transcoding.settings.seedHours.hint':
		'Dateien aus Torrents warten, bis der Torrent so lange geseedet hat (72 sind drei Tage). 0: sofort.',
	'transcoding.settings.deleteTorrent': 'Torrent danach löschen',
	'transcoding.settings.deleteTorrent.hint':
		'Sind alle Dateien eines Torrents verkleinert und die Seedzeit erreicht, löscht Filmarr ihn samt seinen Dateien im Download-Ordner. Erst dann ist der Platz frei.',
	'transcoding.settings.when': 'Wann',
	'transcoding.settings.pause': 'Nur wenn niemand schaut',
	'transcoding.settings.pause.hint': 'Filmarr fragt dafür Jellyfin.',
	'transcoding.settings.stop': 'Laufende Umwandlung abbrechen, wenn jemand schaut',
	'transcoding.settings.stop.hint':
		'Sie fängt später von vorn an. Aus: Sie läuft zu Ende, nur eine neue beginnt nicht.',
	'transcoding.settings.window': 'Vorhandene Dateien nur im Zeitfenster',
	'transcoding.settings.window.hint':
		'Neue Downloads und von Hand Ausgewähltes warten nicht darauf.',
	'transcoding.settings.windowStart': 'Zeitfenster von',
	'transcoding.settings.windowStart.hint': 'Uhrzeit wie 02:00.',
	'transcoding.settings.windowEnd': 'Zeitfenster bis',
	'transcoding.settings.tdarr': 'Tdarr',
	'transcoding.settings.cache': 'Arbeitsordner in Tdarr',
	'transcoding.settings.cache.hint':
		'Dorthin rechnet Tdarr die neue Datei, z. B. /temp. Dort muss Platz für eine ganze Datei sein.',
	'transcoding.settings.pathMap': 'Pfade',
	'transcoding.settings.pathMap.hint':
		'Nur nötig, wenn Tdarr die Medien unter anderen Pfaden sieht als Radarr und Sonarr, z. B. /data/media=/media. Mehrere mit Semikolon trennen.',
	'transcoding.error.paths':
		'Schreib die Pfade als /pfad/in/radarr=/pfad/in/tdarr, mehrere mit Semikolon.',
	'transcoding.error.time': 'Eine Uhrzeit wie 02:00.',
	'transcoding.error.folder': 'Ein Pfad wie /temp.',

	'job.transcoding.run': 'Große Dateien mit Tdarr verkleinern'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
