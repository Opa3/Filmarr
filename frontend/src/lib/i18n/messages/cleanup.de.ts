/** „Aufräumen“: was Platz freigeben könnte und warum (FP-21.1). */
const messages = {
	'cleanup.nav': 'Aufräumen',
	'cleanup.title': 'Aufräumen',
	'cleanup.note': 'Vorschläge: {total} · zusammen {size}',
	'cleanup.hint':
		'Filmarr schlägt vor, was lange niemand geschaut hat. Gelöscht wird nur, was du einzeln bestätigst. Seedende Torrents halten ihren Platz, bis sie entfernt sind.',
	'cleanup.rules':
		'Vorgeschlagen wird, was jemand gesehen hat, aber seit {watched} Monaten nicht mehr; was seit {never} Monaten da ist und nie angeschaut wurde; und was ab {size} belegt und seit {large} Monaten niemand angeschaut hat. Staffeln, die jemand gesehen hat, auch einzeln.',
	'cleanup.rules.noSeasons':
		'Vorgeschlagen wird, was jemand gesehen hat, aber seit {watched} Monaten nicht mehr; was seit {never} Monaten da ist und nie angeschaut wurde; und was ab {size} belegt und seit {large} Monaten niemand angeschaut hat. Serien nur als Ganzes.',
	'cleanup.rules.change': 'Regeln ändern',
	'cleanup.unwatched': 'Alles, was nicht angeschaut wurde',
	'cleanup.error': 'Die Vorschläge ließen sich nicht laden.',
	'cleanup.more': 'Weitere laden ({shown} von {total})',

	'cleanup.kind': 'Art',
	'cleanup.kind.all': 'Alle',
	'cleanup.kind.movie': 'Filme',
	'cleanup.kind.series': 'Serien',
	'cleanup.rule': 'Grund',
	'cleanup.rule.all': 'Alle Gründe',
	'cleanup.rule.never': 'Nie angeschaut',
	'cleanup.rule.long_ago': 'Lange nicht angeschaut',
	'cleanup.rule.large': 'Groß und länger nicht angeschaut',
	'cleanup.view': 'Zeigen',
	'cleanup.view.open': 'Vorschläge',
	'cleanup.view.passed': 'Übergangen ({count})',

	'cleanup.reason.never': 'Hinzugefügt {added} und nie angeschaut.',
	'cleanup.reason.longAgo': 'Zuletzt angeschaut {when}.',
	'cleanup.reason.longAgoBy': 'Zuletzt angeschaut {when}, von {name}.',
	'cleanup.reason.longAgoUnknown':
		'Angeschaut, aber Jellyfin sagt nicht wann. Das gilt als lange her.',
	'cleanup.reason.large': 'Belegt {size}, zuletzt angeschaut {when}.',
	'cleanup.reason.largeBy': 'Belegt {size}, zuletzt angeschaut {when}, von {name}.',
	'cleanup.reason.largeNever': 'Belegt {size}, hinzugefügt {added} und nie angeschaut.',
	'cleanup.reason.largeUnknown': 'Belegt {size}. Angeschaut, aber Jellyfin sagt nicht wann.',

	'cleanup.season': 'Staffel {number}',
	'cleanup.episodes': 'Folgen: {count}',
	'cleanup.requestedBy': 'Gewünscht von {names}',
	'cleanup.sizeUnknown': 'Größe unbekannt',
	'cleanup.passedAt': 'Übergangen {when}',
	'cleanup.dismiss': 'Übergehen',
	'cleanup.dismiss.hint': 'Kommt nicht wieder, bis sich Größe oder Anschauen ändern.',
	'cleanup.restore': 'Wieder vorschlagen',
	'cleanup.actionFailed': 'Das hat nicht geklappt. Bitte noch einmal versuchen.',

	'cleanup.onlyJellyfin':
		'Nur in Jellyfin: {service} hat keine Datei davon. Löschen geht nur in Jellyfin.',
	'cleanup.openJellyfin': 'In Jellyfin öffnen',

	'cleanup.delete.open': 'Löschen …',
	'cleanup.delete.done': 'Gelöscht. Die Liste ist nach dem nächsten Abgleich aktuell.',
	'cleanup.delete.seasonGone': 'Sonarr hat diese Staffel nicht mehr.',
	'cleanup.delete.planSeason':
		'Sonarr überwacht Staffel {season} von „{name}“ nicht mehr und löscht ihre Dateien von der Platte ({count}, {size}). Die Serie und ihre anderen Staffeln bleiben.',

	'cleanup.unknown':
		'Nicht in Jellyfin gefunden: {count}. Ob das angeschaut wurde, weiß Filmarr nicht, deshalb schlägt es nichts davon vor.',

	'cleanup.paused.title': 'Vorschläge pausiert',
	'cleanup.paused.off':
		'„Wiedergaben mitschreiben“ ist aus. Filmarr weiß deshalb nicht, was inzwischen angeschaut wurde, und schlägt nichts zum Löschen vor.',
	'cleanup.paused.stale':
		'Was in Jellyfin angeschaut wurde, ließ sich zuletzt {time} lesen. Aus so alten Daten schlägt Filmarr nichts zum Löschen vor.',
	'cleanup.paused.never':
		'Was in Jellyfin angeschaut wurde, hat Filmarr noch nicht gelesen. Die Vorschläge kommen, sobald das gelingt.',
	'cleanup.paused.settings': 'Zu den Einstellungen für Wiedergaben',

	'cleanup.empty.title': 'Nichts aufzuräumen',
	'cleanup.empty.movie': 'Kein Film passt zu den Regeln',
	'cleanup.empty.series': 'Keine Serie passt zu den Regeln',
	'cleanup.empty.noFiles': 'Filmarr kennt hier noch nichts mit Datei.',
	'cleanup.empty.checked':
		'Mit Datei geprüft: {titles}. Angeschaut in den letzten {watched} Monaten: {lately}. Nie angeschaut, aber noch keine {never} Monate da: {fresh}.',
	'cleanup.empty.hint': 'Wer früher aufräumen will, verkürzt die Monate unter „Regeln ändern“.',
	'cleanup.none.title': 'Keine Vorschläge mit diesen Filtern',
	'cleanup.none.text': 'Mit anderen Filtern oder ohne kommen vielleicht welche.',
	'cleanup.noPassed.title': 'Nichts übergangen',
	'cleanup.noPassed.text': 'Was du übergehst, steht hier, bis sich daran etwas ändert.',
	'cleanup.reset': 'Filter zurücksetzen',

	'cleanup.settings.tab': 'Aufräumen',
	'cleanup.settings.title': 'Aufräumen',
	'cleanup.settings.text':
		'Wann Filmarr vorschlägt, einen Film, eine Serie oder eine Staffel zu löschen. Gelöscht wird nie von selbst.',
	'cleanup.settings.watchedMonths': 'Gesehen, aber seit so vielen Monaten nicht mehr',
	'cleanup.settings.watchedMonths.hint':
		'Was jemand angefangen oder gesehen hat und danach so lange niemand mehr.',
	'cleanup.settings.neverMonths': 'Nie angeschaut und seit so vielen Monaten da',
	'cleanup.settings.neverMonths.hint':
		'Was nie jemand angefangen hat. Was erst kürzer da ist, wird nicht vorgeschlagen.',
	'cleanup.settings.largeGb': 'Groß ab (GB)',
	'cleanup.settings.largeGb.hint':
		'Was mindestens so viel Platz belegt, wird schon früher vorgeschlagen (nächstes Feld).',
	'cleanup.settings.largeMonths': 'Groß und seit so vielen Monaten nicht angeschaut',
	'cleanup.settings.largeMonths.hint':
		'Für große Titel. Nie angeschaut zählt erst, wenn der Titel so lange da ist.',
	'cleanup.settings.seasons': 'Staffeln einzeln vorschlagen',
	'cleanup.settings.seasons.hint':
		'Alte Staffeln einer Serie, die bleibt. Nur Staffeln, die jemand gesehen hat.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
