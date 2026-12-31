/**
 * Einstellungen → Verbindungen: eine Karte je Dienst, der Dialog zum Einrichten, der Webhook,
 * und die Zeile mit dem Stand der Dienste auf der Übersicht und der Systemseite.
 */
const messages = {
	'connections.tab': 'Verbindungen',
	'connections.intro':
		'Je Dienst eine Verbindung. Filmarr prüft jede eingeschaltete Verbindung alle zwei Minuten und merkt selbst, wenn ein Dienst ausfällt.',

	'connections.seerr.purpose':
		'Nimmt die Wünsche entgegen. Filmarr liest Anfragen und gemeldete Probleme und stellt Anfragen für Hermes.',
	'connections.seerr.apiKey':
		'Der API-Key steht in Seerr unter Einstellungen → Allgemein → API-Schlüssel.',
	'connections.radarr.purpose':
		'Sucht und lädt die Filme. Filmarr gleicht Filme, Warteschlange und Importe mit Radarr ab.',
	'connections.radarr.apiKey':
		'Der API-Key steht in Radarr unter Settings → General → Security → API Key.',
	'connections.sonarr.purpose':
		'Sucht und lädt die Serien. Filmarr gleicht Serien, Folgen, Warteschlange und Importe mit Sonarr ab.',
	'connections.sonarr.apiKey':
		'Der API-Key steht in Sonarr unter Settings → General → Security → API Key.',
	'connections.sabnzbd.purpose':
		'Lädt aus dem Usenet. Filmarr sieht, was lädt, und hilft bei Downloads, die hängen.',
	'connections.sabnzbd.apiKey':
		'Der API-Key steht in SABnzbd unter Config → General → Security → API Key (nicht der NZB Key).',
	'connections.qbittorrent.purpose':
		'Lädt Torrents. Filmarr sieht, was lädt, und hilft bei Downloads, die hängen.',
	'connections.qbittorrent.apiKey':
		'Ab qBittorrent 5.2 unter Einstellungen → WebUI → API Key einen Schlüssel erzeugen. Ältere Versionen: Benutzer und Passwort der WebUI.',
	'connections.prowlarr.purpose':
		'Verwaltet die Indexer. Filmarr sieht, welche Indexer gesperrt sind oder Fehler melden.',
	'connections.prowlarr.apiKey':
		'Der API-Key steht in Prowlarr unter Settings → General → Security → API Key.',
	'connections.jellyfin.purpose':
		'Spielt ab. Filmarr liest Bibliothek und Wiedergaben, etwa um zu sehen, was lange niemand geschaut hat.',
	'connections.jellyfin.apiKey':
		'In Jellyfin unter Dashboard → Erweitert → API-Schlüssel einen Schlüssel für Filmarr anlegen.',
	'connections.bazarr.purpose':
		'Holt Untertitel. Filmarr sieht, welche fehlen, und lässt Bazarr nachsuchen.',
	'connections.bazarr.apiKey':
		'Der API-Key steht in Bazarr unter Settings → General → Security → API Key.',

	'connections.tdarr.purpose':
		'Rechnet große Dateien kleiner. Filmarr steuert Tdarr dafür (Einstellungen → Verkleinern). Ohne dieses Verkleinern braucht Filmarr Tdarr nicht.',
	'connections.tdarr.apiKey':
		'Ab Tdarr 3 ist die Anmeldung an: in Tdarr unter Tools → API Keys einen Schlüssel erzeugen. Ohne Anmeldung leer lassen.',

	'connections.state.unknown': 'Wird geprüft',
	'connections.state.ok': 'Verbunden',
	'connections.state.down': 'Nicht erreichbar',
	'connections.state.authFailed': 'Zugang abgelehnt',
	'connections.state.noAdapter': 'Adapter folgt',
	'connections.state.off': 'Abgeschaltet',

	'connections.notSet': 'Noch nicht eingerichtet.',
	'connections.setUp': 'Einrichten',
	'connections.edit': 'Bearbeiten',
	'connections.checkNow': 'Jetzt prüfen',
	'connections.checking': 'Wird geprüft …',
	'connections.stateLabel': 'Stand',
	'connections.version': 'Version',
	'connections.versionUnknown': 'noch unbekannt',
	'connections.address': 'Adresse',
	'connections.checked': 'Geprüft',
	'connections.notChecked': 'Noch nicht geprüft',
	'connections.never': 'noch nie',
	'connections.instance': 'Name im Dienst',
	'connections.lastError': 'Letzter Fehler',
	'connections.lastOk': 'Zuletzt erreichbar {when}.',
	'connections.noAdapter.text':
		'Diese Version von Filmarr kann mit {name} noch nicht sprechen. Die Verbindung bleibt gespeichert und geht, sobald der Adapter da ist.',
	'connections.off.text':
		'Filmarr prüft und nutzt diese Verbindung nicht. Adresse, Zugangsdaten und Webhook bleiben erhalten.',
	'connections.disable': 'Abschalten',
	'connections.enable': 'Einschalten',
	'connections.delete': 'Löschen',
	'connections.deleteConfirm': 'Endgültig löschen',
	'connections.deleteHint':
		'Filmarr vergisst Adresse, Zugangsdaten und das Geheimnis des Webhooks. Abschalten behält alles.',
	'connections.keep': 'Behalten',
	'connections.exists':
		'Für diesen Dienst gibt es schon eine Verbindung. Bitte die Seite neu laden.',

	'connections.dialog.new': '{name} einrichten',
	'connections.dialog.edit': '{name} bearbeiten',
	'connections.field.name': 'Name',
	'connections.field.name.hint': 'Leer: {label}.',
	'connections.field.baseUrl': 'Adresse',
	'connections.field.baseUrl.hint':
		'Wie Filmarr den Dienst erreicht, zum Beispiel {example}. Im selben Docker-Netz geht der Name des Containers.',
	'connections.field.publicUrl': 'Adresse für Links',
	'connections.field.publicUrl.hint':
		'Wohin Links aus Filmarr führen, wenn der Dienst im Browser eine andere Adresse hat. Leer: die Adresse oben.',
	'connections.field.apiKey': 'API-Key',
	'connections.field.username': 'Benutzername',
	'connections.field.password': 'Passwort',
	'connections.field.login.hint':
		'Nur ohne API-Key nötig: der Login der WebUI. Ohne beides muss Filmarrs Adresse in qBittorrent auf der Liste der Adressen ohne Anmeldung stehen.',
	'connections.field.categories': 'Kategorien',
	'connections.field.categories.hint':
		'Die Kategorien für Filme und Serien, mit Kommas getrennt. Alle anderen lässt Filmarr in Ruhe. Leer: die Kategorien, die Radarr und Sonarr für diesen Client eingetragen haben.',
	'connections.create': 'Anlegen',
	'connections.cancel': 'Abbrechen',
	'connections.error.apiKey': 'Bitte den API-Key eintragen.',
	'connections.error.username': 'Zum Passwort gehört ein Benutzername.',
	'connections.test.noAdapter':
		'Adapter folgt: Diese Version von Filmarr kann mit {name} noch nicht sprechen. Speichern geht trotzdem.',

	'connections.webhook.title': 'Webhook',
	'connections.webhook.text':
		'{name} meldet Änderungen sofort an Filmarr, statt dass Filmarr sie erst beim nächsten Abgleich findet.',
	'connections.webhook.lastReceived': 'Zuletzt empfangen {when}',
	'connections.webhook.never': 'Noch keiner empfangen',
	'connections.webhook.address': 'Adresse von Filmarr für {name}',
	'connections.webhook.address.hint':
		'Unter dieser Adresse erreicht {name} Filmarr. Im selben Docker-Netz etwa http://filmarr:8586.',
	'connections.webhook.url': 'Webhook-Adresse',
	'connections.webhook.header': 'Kopfzeile Authorization',
	'connections.webhook.username': 'Benutzername (HTTP Basic)',
	'connections.webhook.password': 'Passwort (HTTP Basic)',
	'connections.webhook.install': 'In {name} eintragen',
	'connections.webhook.installing': 'Wird eingetragen …',
	'connections.webhook.installed': 'Eingetragen. {name} meldet sich ab jetzt bei Filmarr.',
	'connections.webhook.installFailed': 'Nicht eingetragen',
	'connections.webhook.hint.manager':
		'{name} ruft die Adresse dabei einmal zum Test auf und lehnt ab, wenn Filmarr dort nicht antwortet. Ein früherer Eintrag „Filmarr“ wird ersetzt.',
	'connections.webhook.hint.seerr':
		'Seerr hat nur einen Webhook. Ruft er schon eine andere Adresse auf, fragt Filmarr, bevor es ihn ersetzt.',
	'connections.webhook.inUse': 'Seerrs Webhook ruft schon eine andere Adresse auf.',
	'connections.webhook.replace': 'Trotzdem ersetzen',
	'connections.webhook.manual.manager':
		'Von Hand: in {name} unter Settings → Connect → Webhook mit Methode POST, Benutzername und Passwort von oben.',
	'connections.webhook.manual.jellyfin':
		'Im Webhook-Plugin von Jellyfin eine „Generic Destination“ mit dieser Adresse anlegen und unter „Headers“ die Kopfzeile Authorization mit dem Wert oben eintragen. Dann „Item Added“, „Playback Start“ und „Playback Stop“ sowie „Movies“ und „Episodes“ ankreuzen, dazu „Send All Properties (ignores template)“, und speichern.',
	'connections.webhook.renew': 'Neues Geheimnis',
	'connections.webhook.renewConfirm': 'Ja, neues Geheimnis',
	'connections.webhook.renewHint':
		'Das alte gilt sofort nicht mehr. Danach den Webhook im Dienst neu eintragen.',
	'connections.webhook.secretError':
		'Das Geheimnis passt nicht mehr zum Schlüssel von Filmarr. Ein neues hilft.',

	'connections.summary.title': 'Dienste',
	'connections.audioarr.title': 'AudioARR',
	'connections.audioarr.text':
		'Die Schwester-App für Hörbücher. Filmarr liest nur aus ihr, mit ihrem API-Key: für die gemeinsame Übersicht und für das Hörbuch zu einem Film. Ohne diese Verbindung arbeitet Filmarr wie bisher.',
	'connections.audioarr.url': 'Adresse',
	'connections.audioarr.url.hint':
		'So erreicht Filmarr AudioARR, zum Beispiel http://audioarr:8585 im selben Docker-Netz.',
	'connections.audioarr.apiKey': 'API-Key',
	'connections.audioarr.apiKey.hint':
		'Der API-Key aus AudioARR unter Einstellungen → Anmeldung. Nur Lesen, Filmarr ändert dort nichts.',
	'connections.audioarr.publicUrl': 'Öffentliche Adresse',
	'connections.audioarr.publicUrl.hint':
		'So öffnest du AudioARR im Browser. Links aus Filmarr führen dorthin. Leer: die Adresse oben.',

	'connections.summary.text': 'Stand der Verbindungen, geprüft alle zwei Minuten.',
	'connections.summary.manage': 'Verbindungen verwalten',
	'connections.summary.empty': 'Noch keine Verbindungen.',

	'job.connections.check': 'Dienste prüfen'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
