/** Einstellungen → Benachrichtigungen: Kanäle, Regeln, Protokoll, Web-Push (FP-15). */
const messages = {
	'notifications.tab': 'Benachrichtigungen',

	'notifications.overview.title': 'Kanäle',
	'notifications.overview.text':
		'Wohin Filmarr Nachrichten schickt. Ein Kanal schickt erst, wenn er eingeschaltet und vollständig ist.',
	'notifications.overview.loadFailed': 'Die Kanäle ließen sich nicht laden.',
	'notifications.state.off': 'Aus',
	'notifications.state.ready': 'Bereit',
	'notifications.state.incomplete': 'Unvollständig',
	'notifications.missing': 'Es fehlt: {fields}',
	'notifications.incomplete':
		'Eingeschaltet, aber unvollständig. Bis das ausgefüllt ist, kommt über diesen Kanal nichts an. Es fehlt: {fields}.',
	'notifications.field.url': 'Adresse',
	'notifications.field.devices': 'ein angemeldetes Gerät',
	'notifications.enabled': 'Verwenden',

	'notifications.language.title': 'Sprache der Nachrichten',
	'notifications.language.text': 'Gilt für alle Kanäle.',
	'notifications.language': 'Sprache',
	'notifications.language.de': 'Deutsch',
	'notifications.language.en': 'Englisch',
	'notifications.noAddress':
		'Unter „Allgemein“ steht keine Adresse von Filmarr. Nachrichten kommen dann ohne Link, nur Web-Push öffnet die Seite trotzdem.',
	'notifications.noAddress.link': 'Adresse eintragen',
	'notifications.address': 'Links in den Nachrichten führen auf {address}.',

	'notifications.push.title': 'Web-Push',
	'notifications.push.text':
		'An die Browser und Handys, die hier angemeldet sind. Filmarr braucht dafür keinen fremden Dienst. „Verbindung testen“ schickt allen Geräten eine Testnachricht.',
	'notifications.push.short': 'Push',
	'notifications.email.title': 'E-Mail',
	'notifications.email.text': 'Über einen Mailserver (SMTP).',
	'notifications.email.short': 'E-Mail',
	'notifications.matrix.title': 'Matrix',
	'notifications.matrix.text': 'In einen Raum, mit dem Konto, dessen Zugangs-Token hier steht.',
	'notifications.matrix.short': 'Matrix',
	'notifications.ntfy.title': 'ntfy',
	'notifications.ntfy.text': 'An ein Thema auf ntfy.sh oder einem eigenen ntfy-Server.',
	'notifications.ntfy.short': 'ntfy',
	'notifications.webhook.title': 'Webhook',
	'notifications.webhook.text':
		'Als JSON an eine Adresse, die du selbst auswertest, oder in einen Discord-Kanal.',
	'notifications.webhook.short': 'Webhook',

	'notifications.email.host': 'Server',
	'notifications.email.port': 'Port',
	'notifications.email.security': 'Verschlüsselung',
	'notifications.email.security.hint': 'STARTTLS für Port 587, TLS für Port 465.',
	'notifications.email.security.starttls': 'STARTTLS',
	'notifications.email.security.tls': 'TLS',
	'notifications.email.security.none': 'Keine',
	'notifications.email.username': 'Benutzername',
	'notifications.email.password': 'Passwort',
	'notifications.email.sender': 'Absender',
	'notifications.email.to': 'Empfänger',
	'notifications.email.to.hint': 'Mehrere Adressen mit Komma trennen.',

	'notifications.matrix.homeserver': 'Server',
	'notifications.matrix.room': 'Raum',
	'notifications.matrix.room.hint':
		'Kennung (!abc:example.org) oder Alias (#filmarr:example.org). Das Konto muss im Raum sein.',
	'notifications.matrix.token': 'Zugangs-Token',
	'notifications.matrix.token.hint': 'Am besten von einem eigenen Konto für Filmarr.',

	'notifications.ntfy.url': 'Server',
	'notifications.ntfy.topic': 'Thema',
	'notifications.ntfy.token': 'Zugangs-Token',
	'notifications.ntfy.token.hint': 'Nur für ein geschütztes Thema.',

	'notifications.webhook.url': 'Adresse',
	'notifications.webhook.url.hint':
		'Gilt als Geheimnis, weil Discord seinen Schlüssel in die Adresse schreibt.',
	'notifications.webhook.format': 'Format',
	'notifications.webhook.format.json': 'JSON von Filmarr',
	'notifications.webhook.format.discord': 'Discord',

	'notifications.push.devices': 'Angemeldete Geräte',
	'notifications.push.devices.empty':
		'Noch kein Gerät angemeldet. Melde diesen Browser an, damit Web-Push etwas zustellen kann.',
	'notifications.push.unnamed': 'Gerät ohne Namen',
	'notifications.push.this': 'Dieser Browser',
	'notifications.push.thisSubscribed': 'Dieser Browser bekommt Web-Push.',
	'notifications.push.subscribe': 'Diesen Browser anmelden',
	'notifications.push.subscribing': 'Wird angemeldet …',
	'notifications.push.unsubscribe': 'Diesen Browser abmelden',
	'notifications.push.remove': 'Abmelden',
	'notifications.push.removeLabel': '{name} abmelden',
	'notifications.push.since': 'Angemeldet von {login}, {when}',
	'notifications.push.lastSuccess': 'zuletzt zugestellt {when}',
	'notifications.push.unsupported': 'Dieser Browser kann keine Push-Nachrichten empfangen.',
	'notifications.push.insecure':
		'Web-Push geht nur über HTTPS. Öffne Filmarr über seine HTTPS-Adresse, um diesen Browser anzumelden.',
	'notifications.push.needsInstall':
		'Auf iPhone und iPad bekommt nur die installierte App Push-Nachrichten: In Safari „Teilen“ → „Zum Home-Bildschirm“ wählen, Filmarr von dort öffnen und hier anmelden.',
	'notifications.push.deviceName': '{browser} auf {system}',
	'notifications.push.denied':
		'Benachrichtigungen sind für Filmarr in diesem Browser blockiert. Erlaube sie in den Einstellungen der Website und versuche es noch einmal.',
	'notifications.push.noWorker':
		'Der Service Worker von Filmarr läuft nicht. Lade die Seite neu und versuche es noch einmal.',
	'notifications.push.failed': 'Der Browser hat abgelehnt: {reason}',

	'notifications.rules.title': 'Regeln',
	'notifications.rules.text':
		'Worüber jeder Kanal Bescheid gibt. Ein ausgeschalteter Kanal schickt nichts und behält seine Auswahl.',
	'notifications.rules.group': 'Gruppe',
	'notifications.rules.choose': '{group} über {channel}',
	'notifications.rules.off': 'aus',
	'notifications.group.available': 'Verfügbar',
	'notifications.group.available.hint':
		'Film, Staffel oder neue Folgen sind in Jellyfin angekommen',
	'notifications.group.approval': 'Freigabe',
	'notifications.group.approval.hint': 'Eine Anfrage in Seerr wartet auf Freigabe',
	'notifications.group.attention': 'Eingriff nötig',
	'notifications.group.attention.hint': 'Import hängt, Download fehlgeschlagen',
	'notifications.group.service': 'Dienste',
	'notifications.group.service.hint': 'Ein Dienst ist ausgefallen oder wieder da',
	'notifications.group.error': 'Fehler',
	'notifications.group.error.hint': 'Eine Aufgabe von Filmarr ist fehlgeschlagen',
	'notifications.group.activity': 'Alltägliches',
	'notifications.group.activity.hint': 'Anfrage angelegt, Download gestartet',

	'notifications.group.summary': 'Wochenübersicht',
	'notifications.group.summary.hint': 'Einmal pro Woche, wenn sie unten eingeschaltet ist',

	'notifications.summary.title': 'Wochenübersicht',
	'notifications.summary.text':
		'Einmal pro Woche eine Nachricht: was in Jellyfin angekommen ist, was seit mehr als einer Woche hängt und was auf eine Entscheidung wartet, jeweils mit der Person, die es angefragt hat. Eine leere Übersicht wird nicht verschickt.',
	'notifications.summary.enabled': 'Wochenübersicht schicken',
	'notifications.summary.day': 'Wochentag',
	'notifications.summary.day.monday': 'Montag',
	'notifications.summary.day.tuesday': 'Dienstag',
	'notifications.summary.day.wednesday': 'Mittwoch',
	'notifications.summary.day.thursday': 'Donnerstag',
	'notifications.summary.day.friday': 'Freitag',
	'notifications.summary.day.saturday': 'Samstag',
	'notifications.summary.day.sunday': 'Sonntag',
	'notifications.summary.time': 'Uhrzeit',
	'notifications.summary.time.hint':
		'Zum Beispiel 08:00, in der Zeitzone des Servers. Tag oder Uhrzeit zu ändern schickt nie sofort.',
	'notifications.summary.next': 'Die nächste geht am {date} raus ({zone}).',
	'notifications.summary.off': 'Ausgeschaltet. „Jetzt eine senden“ geht trotzdem.',
	'notifications.summary.ways': 'Geht über: {channels}.',
	'notifications.summary.noWay':
		'Kein eingeschalteter Kanal hat die Wochenübersicht in seinen Regeln. So kommt sie nirgends an.',
	'notifications.summary.last': 'Zuletzt verschickt: {date}',
	'notifications.summary.send': 'Jetzt eine senden',
	'notifications.summary.sending': 'Wird zusammengestellt …',
	'notifications.summary.sent':
		'Unterwegs über {channels}. Im Protokoll steht gleich, ob sie ankam.',
	'notifications.summary.sent.nowhere':
		'Nicht verschickt: kein Kanal bekommt sie. So sähe sie aus:',
	'notifications.summary.sent.demo': 'Demo: nichts verschickt. So sähe sie aus:',
	'notifications.summary.demo':
		'Filmarr läuft mit der Demo-Welt. Die Wochenübersicht wird nur angezeigt, nie verschickt.',

	'notifications.log.title': 'Protokoll',
	'notifications.log.text':
		'Jede Zustellung mit ihrem Ergebnis, neueste zuerst. Was nicht ankam, versucht Filmarr bis zu fünfmal.',
	'notifications.log.show': 'Zeigen',
	'notifications.log.all': 'Alle',
	'notifications.log.onlyFailed': 'Fehlgeschlagen',
	'notifications.log.empty': 'Noch nichts verschickt.',
	'notifications.log.emptyFailed': 'Nichts fehlgeschlagen.',
	'notifications.log.sent': 'zugestellt',
	'notifications.log.failed': 'fehlgeschlagen',
	'notifications.log.gone': 'Gerät abgemeldet',
	'notifications.log.device': 'an {name}',
	'notifications.log.deviceGone': 'an ein abgemeldetes Gerät',
	'notifications.log.recipient': 'an {name}',
	'notifications.log.attempts': 'Versuche: {attempts}',
	'notifications.log.more': 'Ältere laden',
	'notifications.log.reload': 'Aktualisieren',

	'job.notify.collect': 'Benachrichtigungen: Verlauf lesen',
	'job.notify.send': 'Benachrichtigung senden',
	'job.notify.summary': 'Wochenübersicht: Termin prüfen'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
