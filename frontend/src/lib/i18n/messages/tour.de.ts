/** Der Rundgang durch die Seiten (lib/tour): wenige Karten, jede an ihrer Stelle. */
const messages = {
	'tour.progress': 'Schritt {step} von {total}',
	'tour.close': 'Rundgang beenden',
	'tour.skip': 'Überspringen',
	'tour.back': 'Zurück',
	'tour.next': 'Weiter',
	'tour.start': 'Los geht’s',
	'tour.finish': 'Fertig',
	'tour.restart': 'Rundgang starten',

	'tour.welcome.title': 'Ein kurzer Rundgang',
	'tour.welcome.text':
		'Filmarr steht zwischen Hermes und deinen Diensten. In wenigen Schritten siehst du, wo was liegt. Weiter geht es auch mit den Pfeiltasten, Esc beendet den Rundgang.',
	'tour.overview.title': 'Übersicht',
	'tour.overview.text':
		'Auf einen Blick: ob alle Dienste erreichbar sind, was auf eine Freigabe wartet, was lädt, was hängt und was zuletzt in Jellyfin angekommen ist. Jede Zahl führt zur passenden Seite.',
	'tour.problems.title': 'Eingriffe',
	'tour.problems.text':
		'Was ohne dich nicht weitergeht, landet hier mit dem Grund in einem Satz: ein Import hängt, nichts gefunden, ein Dienst meldet einen Fehler. Du entscheidest per Knopf oder im Chat mit Hermes. Die Zahl in der Navigation zeigt, wie viele warten.',
	'tour.requests.title': 'Anfragen',
	'tour.requests.text':
		'Alle Anfragen aus Seerr, auch die von Hermes. Wartende gibst du hier frei oder lehnst sie ab, und bei freigegebenen siehst du, wo der Titel gerade steht.',
	'tour.titles.title': 'Filme & Serien',
	'tour.titles.text':
		'Alles, was Radarr und Sonarr kennen, mit seinem Stand. Die Seite eines Titels zeigt seine Spur von der Anfrage bis zu den Untertiteln.',
	'tour.subtitles.title': 'Untertitel',
	'tour.subtitles.text':
		'Wo Bazarr Untertitel vermisst, in welchen Sprachen und seit wann. Von hier lässt du Bazarr suchen oder wählst einen Treffer selbst.',
	'tour.playback.title': 'Wiedergaben',
	'tour.playback.text':
		'Wer wann was in Jellyfin geschaut hat und was gerade läuft. „Nicht mehr angeschaut“ zeigt, was lange niemand geöffnet hat und wie viel Platz es belegt.',
	'tour.settings.title': 'Einstellungen',
	'tour.settings.text':
		'Unter Verbindungen trägst du Dienste ein, unter Hermes den Zugang für den Agenten. Benachrichtigungen, Eingriffe und Wiedergaben legen fest, wer was erfährt und was Filmarr selbst tun darf.',
	'tour.done.title': 'Das war’s',
	'tour.done.text':
		'Aktivität, Kalender, Statistik und System findest du ebenfalls in der Navigation. Den Rundgang startest du jederzeit wieder im Menü deines Kontos.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
