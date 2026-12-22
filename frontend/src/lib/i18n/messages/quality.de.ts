/** „Qualität“: Regeln für Auflösung, Größe und Sprachen (FP-21.4). */
const messages = {
	'quality.settings.tab': 'Qualität',
	'quality.settings.title': 'Qualität',
	'quality.settings.text':
		'Wie scharf, wie groß und in welcher Sprache Filme und Serien sein sollen. Filmarr trägt die Regeln als Profil „Filmarr“ in Radarr, Sonarr und Bazarr ein. Ausgeschaltet ändert Filmarr dort nichts.',
	'quality.settings.enabled': 'Qualitätsregeln anwenden',
	'quality.settings.enabled.hint':
		'Aus: Radarr, Sonarr und Bazarr bleiben, wie sie sind. An: Filmarr legt das Profil „Filmarr“ an und hält es aktuell. Welche Titel es bekommen, bestimmst du weiter unten.',

	'quality.settings.resolution': 'Auflösung',
	'quality.settings.minResolution': 'Kleinste Auflösung',
	'quality.settings.minResolution.hint': 'Was darunter liegt, wird nicht geladen.',
	'quality.settings.maxResolution': 'Größte Auflösung',
	'quality.settings.maxResolution.hint':
		'1080p heißt: kein 4K. Was darüber liegt, wird nie geladen; eine 4K-Datei, die schon da ist, bleibt.',
	'quality.settings.upgrades': 'Bessere Fassungen nachladen',
	'quality.settings.upgrades.hint':
		'Radarr und Sonarr ersetzen eine Datei, wenn eine bessere erscheint: höhere Auflösung bis zur größten oben oder mehr der gewünschten Sprachen. Aus: Was einmal da ist, bleibt.',
	'quality.resolution.480': '480p (SD)',
	'quality.resolution.720': '720p (HD)',
	'quality.resolution.1080': '1080p (Full HD)',
	'quality.resolution.2160': '2160p (4K)',

	'quality.settings.size': 'Größe',
	'quality.settings.maxMovie': 'Film: höchstens (GB)',
	'quality.settings.maxMovie.hint': 'Eine größere Fassung wird nicht geladen. 0: kein Limit.',
	'quality.settings.maxEpisode': 'Einzelne Folge: höchstens (GB)',
	'quality.settings.maxEpisode.hint':
		'Eine größere Fassung wird nicht geladen. Folgen mit Datum statt Nummer (tägliche Sendungen) haben kein Limit. 0: kein Limit.',
	'quality.settings.maxSeason': 'Ganze Staffel als Paket: höchstens (GB)',
	'quality.settings.maxSeason.hint':
		'Gilt für ein Paket mit einer ganzen Staffel. Ein Paket mit mehreren Folgen, aber nicht der ganzen Staffel, hat kein Limit. 0: kein Limit.',

	'quality.settings.audio': 'Ton',
	'quality.settings.audio.first': 'Ton: erste Wahl',
	'quality.settings.audio.first.hint':
		'Eine Fassung mit dieser Sprache wird jeder anderen vorgezogen, auch einer mit höherer Auflösung. Bei gleicher Sprache gewinnt die höhere Auflösung.',
	'quality.settings.audio.second': 'Ton: zweite Wahl',
	'quality.settings.audio.second.hint':
		'Gibt es die erste nicht, wird diese genommen, zum Beispiel Englisch, wenn es nichts auf Deutsch gibt.',
	'quality.settings.audio.third': 'Ton: dritte Wahl',
	'quality.settings.audio.fourth': 'Ton: vierte Wahl',
	'quality.settings.audioOriginal': 'Originalsprache des Titels als letzte Wahl',
	'quality.settings.audioOriginal.hint':
		'Ein koreanischer Film, den es nur im Original gibt, wird dann auch genommen.',
	'quality.settings.audioRequired': 'Nur Fassungen in einer dieser Sprachen',
	'quality.settings.audioRequired.hint':
		'Aus: Gibt es keine dieser Sprachen, wird trotzdem eine andere Fassung geladen. Die Sprachen entscheiden dann nur, welche von mehreren gewählt wird.',

	'quality.settings.subtitles': 'Untertitel (Bazarr)',
	'quality.settings.subtitles.first': 'Untertitel: erste Sprache',
	'quality.settings.subtitles.first.hint': 'Alle vier leer: Filmarr ändert in Bazarr nichts.',
	'quality.settings.subtitles.second': 'Untertitel: zweite Sprache',
	'quality.settings.subtitles.third': 'Untertitel: dritte Sprache',
	'quality.settings.subtitles.fourth': 'Untertitel: vierte Sprache',
	'quality.settings.subtitleSkip': 'Keinen Untertitel in einer Sprache, die der Ton schon hat',
	'quality.settings.subtitleSkip.hint':
		'Ein deutscher Film bekommt dann keinen deutschen Untertitel.',

	'quality.language.none': '— keine —',
	'quality.language.de': 'Deutsch',
	'quality.language.en': 'Englisch',
	'quality.language.fr': 'Französisch',
	'quality.language.es': 'Spanisch',
	'quality.language.it': 'Italienisch',
	'quality.language.nl': 'Niederländisch',
	'quality.language.pt': 'Portugiesisch',
	'quality.language.ru': 'Russisch',
	'quality.language.pl': 'Polnisch',
	'quality.language.tr': 'Türkisch',
	'quality.language.ja': 'Japanisch',
	'quality.language.ko': 'Koreanisch',
	'quality.language.zh': 'Chinesisch',
	'quality.language.sv': 'Schwedisch',
	'quality.language.da': 'Dänisch',
	'quality.language.fi': 'Finnisch',

	'quality.status.title': 'Stand in den Diensten',
	'quality.status.text':
		'Was Filmarr in Radarr, Sonarr und Bazarr eingetragen hat und wie viele Titel schon auf dem Profil „Filmarr“ stehen.',
	'quality.status.off': 'Die Regeln sind ausgeschaltet. Filmarr ändert in den Diensten nichts.',
	'quality.status.unwritten':
		'Die Regeln sind gespeichert. Filmarr schreibt sie spätestens in sechs Stunden in die Dienste, mit „Jetzt abgleichen“ sofort.',
	'quality.service.not_connected': 'Nicht verbunden',
	'quality.service.error': 'Nicht erreichbar',
	'quality.service.ready': 'Profil eingetragen',
	'quality.service.no_profile': 'Noch kein Profil',
	'quality.connect': 'Verbindung einrichten',
	'quality.titles': 'Titel auf dem Profil: {on} von {total}',
	'quality.elsewhere': 'Die anderen stehen auf: {profiles}',
	'quality.noProfile': 'ohne Profil',

	'quality.seerr.ok': 'Seerr gibt neuen Titeln in {service} das Profil „Filmarr“.',
	'quality.seerr.other':
		'Seerr legt neue Titel in {service} mit einem anderen Profil an. Drück in Seerr beim Server „{server}“ auf „Test“, wähle dann das Standardprofil „Filmarr“ und speichere, sonst wechseln neue Titel erst bei „Auf Titel anwenden“.',
	'quality.seerr.later':
		'Sobald das Profil „Filmarr“ in {service} steht („Jetzt abgleichen“), kannst du es in Seerr als Standardprofil wählen.',
	'quality.seerr.error': 'Seerr ließ sich nicht fragen: {reason}',

	'quality.last': 'Zuletzt abgeglichen',
	'quality.last.title': 'Letzter Abgleich',
	'quality.state.done': 'Geschrieben',
	'quality.state.unchanged': 'Unverändert',
	'quality.state.skipped': 'Übersprungen',
	'quality.state.failed': 'Fehlgeschlagen',
	'quality.change.formats': 'Formate',
	'quality.change.profile': 'Profil',
	'quality.change.removed': 'alte Formate entfernt',
	'quality.change.languages': 'Sprachen',
	'quality.change.default': 'Standard für neue Titel',
	'quality.reason.no_connection': 'nicht verbunden',
	'quality.reason.no_languages': 'keine Untertitelsprache gewählt',

	'quality.sync': 'Jetzt abgleichen',
	'quality.syncing': 'Gleicht ab …',
	'quality.sync.hint': 'Schreibt die Regeln jetzt in die Dienste. Kein Titel wird umgestellt.',
	'quality.sync.done': 'Abgeglichen.',
	'quality.sync.nothing':
		'Nichts geschrieben: Alle Dienste wurden übersprungen, Näheres steht unter „Letzter Abgleich“.',
	'quality.sync.failed': 'Nicht überall hat das geklappt, Näheres steht unter „Letzter Abgleich“.',

	'quality.apply': 'Auf Titel anwenden …',
	'quality.apply.hint': 'Stellt vorhandene Filme und Serien auf das Profil „Filmarr“ um.',
	'quality.apply.intro':
		'Filmarr schreibt die Regeln in die Dienste und stellt diese Titel auf das Profil „Filmarr“ um:',
	'quality.apply.row': '{service}: {count} von {total}',
	'quality.apply.keeps':
		'Dateien, Überwachung und Ordner bleiben, wie sie sind, und nichts wird gelöscht. Eine Datei über der größten Auflösung bleibt auch beim Nachladen. Eine zu kleine, zu große oder ohne gewünschte Sprache ersetzen Radarr und Sonarr nur, wenn „Bessere Fassungen nachladen“ an ist und eine passende Fassung erscheint.',
	'quality.apply.go': 'Jetzt umstellen',
	'quality.applying': 'Stellt um …',
	'quality.apply.nothing': 'Alle Titel stehen schon auf dem Profil „Filmarr“.',
	'quality.apply.noService': 'Es ist kein Dienst verbunden, also gibt es nichts umzustellen.',
	'quality.apply.done': 'Umgestellt: {moved}.',
	'quality.apply.none': 'Es gab nichts umzustellen.',
	'quality.apply.failed': 'Nicht alles ließ sich umstellen: {reason}',
	'quality.apply.partly': 'Umgestellt: {moved}. Nicht alles ließ sich umstellen: {reason}',
	'quality.apply.slow':
		'Bei vielen Titeln dauert das einige Minuten, vor allem in Bazarr. Bricht die Verbindung vorher ab, arbeitet Filmarr weiter; später unter „Titel auf dem Profil“ nachsehen.',
	'quality.cancel': 'Abbrechen',
	'quality.close': 'Schließen',
	'quality.error.disabled': 'Die Regeln sind ausgeschaltet. Erst einschalten und speichern.',
	'quality.error.busy':
		'Es läuft gerade schon ein Abgleich oder eine Umstellung. Gleich noch einmal versuchen.',
	'quality.error.duplicate': 'Jede Sprache darf nur einmal vorkommen.',
	'quality.error.range': 'Die kleinste Auflösung darf nicht über der größten liegen.',
	'quality.error.unreachable': 'Ein Dienst ließ sich nicht fragen: {reason}',

	'job.quality.sync': 'Qualitätsregeln in Radarr, Sonarr und Bazarr abgleichen'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
