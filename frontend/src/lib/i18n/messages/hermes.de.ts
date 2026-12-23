/** The page "Hermes" of the settings: the chat agent, its token and its Seerr account. */
const messages = {
	'hermes.tab': 'Hermes',

	'hermes.settings.title': 'Hermes Agent',
	'hermes.settings.text':
		'Der Chat-Agent sucht über Filmarr Filme und Serien und fragt sie in Seerr an. Hörbücher bleiben bei AudioARR.',
	'hermes.enabled': 'Werkzeuge für den Agenten bereitstellen',
	'hermes.enabled.hint':
		'Aus: Filmarr antwortet unter /mcp mit „nicht gefunden“, und Hermes sieht keine Werkzeuge.',
	'hermes.language': 'Sprache der Antworten',
	'hermes.language.hint':
		'In dieser Sprache schreibt Filmarr die Sätze, die Hermes weitergibt, und sucht Titel in Seerr.',
	'hermes.language.de': 'Deutsch',
	'hermes.language.en': 'Englisch',
	'hermes.interventions': 'Eingriffe',
	'hermes.decisions': 'Eingriffe über den Agenten erlauben',
	'hermes.decisions.hint':
		'An: Hermes meldet Eingriffe mit ihren Möglichkeiten, sieht die Werkzeuge dafür und handelt erst, wenn jemand im Chat ausdrücklich eine Möglichkeit gewählt hat. Auf Wunsch bricht Hermes dann jede offene Anfrage ab, nicht nur eigene. Aus: Hermes sagt nur, dass in Filmarr etwas zu entscheiden ist.',
	'hermes.deletions': 'Löschen über den Agenten erlauben',
	'hermes.deletions.hint':
		'An: Hermes kann Filme und Serien aus Radarr oder Sonarr löschen, auf Wunsch mit Dateien, und nur nach einer Rückfrage mit Bestätigung im Chat. Aus: Löschen nur auf der Titelseite in Filmarr.',
	'hermes.people.heading': 'Personen',
	'hermes.people': 'Personen unterscheiden',
	'hermes.people.hint':
		'Aus: jede Nachricht an Hermes zählt als deine, Anfragen laufen unter dem Seerr-Konto unten. An: Hermes sagt bei jedem Aufruf, wer geschrieben hat, und Filmarr fragt unter dem eigenen Seerr-Konto dieser Person an. Wer was darf, steht unter Einstellungen → Personen. Trag dich dort vorher selbst mit deinem Namen im Chat und „Alles“ ein.',
	'hermes.warn.noToken': 'Noch kein Token: Hermes kommt erst herein, wenn unten eines erzeugt ist.',
	'hermes.warn.noAccount':
		'Noch kein Seerr-Konto gewählt: Hermes kann suchen, aber nichts anfragen.',

	'hermes.account.title': 'Seerr-Konto für Anfragen',
	'hermes.account.text':
		'Anfragen über Hermes laufen unter diesem Konto und sind sofort freigegeben. Mit „Personen unterscheiden“ nur noch die von Admins ohne eigenes Seerr-Konto.',
	'hermes.account.label': 'Konto',
	'hermes.account.none': 'Kein Konto (Hermes fragt nichts an)',
	'hermes.account.admin': 'Admin',
	'hermes.account.mayNotRequest': 'darf nicht anfragen',
	'hermes.account.gone': 'Konto {id} (gibt es in Seerr nicht mehr)',
	'hermes.account.hint':
		'Hermes bricht nur Anfragen dieses Kontos ab, auch solche, die direkt in Seerr gestellt wurden. Mit „Personen unterscheiden“ auch die eigenen der Person.',
	'hermes.account.cannotRequest':
		'Dieses Konto darf in Seerr nichts anfragen. Seerr würde jede Anfrage von Hermes ablehnen.',
	'hermes.account.noConnection':
		'Seerr ist in Filmarr noch nicht verbunden oder ausgeschaltet. Erst die Verbindung zu Seerr einrichten, dann hier das Konto wählen.',
	'hermes.account.connections': 'Zu den Verbindungen',
	'hermes.account.error': 'Seerr hat die Liste der Personen nicht geliefert: {message}',

	'hermes.setup.title': 'In Hermes eintragen',
	'hermes.setup.text': 'Hermes bindet Filmarr als MCP-Server ein, neben AudioARR.',
	'hermes.setup.address': 'Adresse für Hermes',
	'hermes.setup.addressHint':
		'Steht hier nicht die Adresse, unter der Hermes Filmarr erreicht, im Reiter „Allgemein“ die Adresse von Filmarr eintragen.',

	'hermes.token.set':
		'Ein Token ist hinterlegt. Filmarr kennt nur seine Prüfsumme und kann es nicht noch einmal zeigen.',
	'hermes.token.none': 'Noch kein Token. Ohne Token kommt Hermes nicht herein.',
	'hermes.token.create': 'Token erzeugen',
	'hermes.token.replace': 'Neues Token erzeugen',
	'hermes.token.replaceConfirm': 'Altes Token ersetzen',
	'hermes.token.replaceHint':
		'Das alte Token gilt dann sofort nicht mehr. Hermes braucht das neue.',
	'hermes.token.delete': 'Token löschen',
	'hermes.token.deleteConfirm': 'Token endgültig löschen',
	'hermes.token.deleteHint': 'Hermes kommt danach nicht mehr herein.',
	'hermes.token.keep': 'Behalten',
	'hermes.token.created': 'Neues Token. Jetzt kopieren, es wird nicht noch einmal angezeigt:',

	'hermes.snippet.title': 'Eintrag in ~/.hermes/config.yaml',
	'hermes.snippet.withToken': 'Das neue Token steht schon drin.',
	'hermes.snippet.placeholder': 'Statt <TOKEN> das Token einsetzen.',

	'hermes.steps.title': 'So geht es',
	'hermes.steps.1':
		'Oben „Werkzeuge für den Agenten bereitstellen“ einschalten und das Seerr-Konto wählen.',
	'hermes.steps.2':
		'In Seerr unter Einstellungen, Netzwerk den CSRF-Schutz ausschalten. Sonst lehnt Seerr jede Anfrage ab.',
	'hermes.steps.3':
		'Ein Token erzeugen und den Eintrag kopieren, solange das Token angezeigt wird.',
	'hermes.steps.4':
		'Den Eintrag in ~/.hermes/config.yaml unter mcp_servers einfügen. Steht dort schon audioarr, kommt filmarr daneben.',
	'hermes.steps.5':
		'In Hermes /reload-mcp schicken oder Hermes neu starten. Die Werkzeuge heißen dann mcp_filmarr_….',
	'hermes.steps.6':
		'Den Skill aus docs/hermes/SKILL.md nach ~/.hermes/skills/media/filmarr/SKILL.md legen und in Hermes /reset schicken.',

	'hermes.tools.title': 'Werkzeuge',
	'hermes.tools.text': 'Was Hermes über Filmarr tun kann.',
	'hermes.tools.readOnly': 'nur lesen',
	'hermes.tools.changes': 'ändert etwas',
	'hermes.tools.destructive': 'entfernt etwas',
	'hermes.tools.switch.decisions': 'nur mit „Eingriffe erlauben“',
	'hermes.tools.switch.deletions': 'nur mit „Löschen erlauben“',
	'hermes.tool.search_media':
		'Sucht Filme und Serien und sagt, ob sie schon da, angefragt oder anfragbar sind.',
	'hermes.tool.request_media':
		'Fragt einen Film, eine Serie oder einzelne Staffeln unter dem gewählten Konto an, ohne Freigabe.',
	'hermes.tool.cancel_request':
		'Bricht eine Anfrage des gewählten Kontos ab und lässt Radarr oder Sonarr nicht weiter suchen.',
	'hermes.tool.service_status': 'Sagt, ob alle verbundenen Dienste erreichbar sind.',
	'hermes.tool.list_requests': 'Listet die Anfragen mit ihrem Stand: offen, mit Problem oder alle.',
	'hermes.tool.get_status':
		'Sagt, wo ein Film oder eine Serie steht, mit Staffeln und Download. Danach meldet Filmarr, was daraus wird.',
	'hermes.tool.queue': 'Zeigt, was gerade lädt, wie weit es ist und was hängt.',
	'hermes.tool.whats_new': 'Sagt, was in den letzten Tagen in Jellyfin angekommen ist.',
	'hermes.tool.whats_coming':
		'Sagt, was bald erscheint: Folgen und Filme, die Radarr und Sonarr überwachen.',
	'hermes.tool.search_subtitles':
		'Lässt Bazarr fehlende Untertitel suchen: für einen Film, eine Serie, eine Staffel, eine Folge oder nur eine Sprache.',
	'hermes.tool.list_decisions': 'Listet die offenen Eingriffe mit Satz und Möglichkeiten.',
	'hermes.tool.get_decision':
		'Zeigt einen Eingriff mit Grund, den Worten des Dienstes und den Möglichkeiten.',
	'hermes.tool.decide_request':
		'Gibt eine Anfrage frei oder lehnt sie ab, wenn jemand das im Chat gesagt hat.',
	'hermes.tool.find_releases':
		'Lässt Radarr oder Sonarr jetzt nach Releases suchen und listet die Treffer.',
	'hermes.tool.grab_release':
		'Lädt den gewählten Treffer. Ein Download des Titels in der Warteschlange wird vorher entfernt, seine Daten gelöscht und sein Release gesperrt.',
	'hermes.tool.manual_import':
		'Importiert die Dateien eines fertigen Downloads von Hand, auf Wunsch erst als Vorschau.',
	'hermes.tool.retry':
		'Versucht es noch einmal: Import prüfen, neu suchen, Anfrage neu übergeben, Untertitel suchen, Dienst prüfen.',
	'hermes.tool.remove_download':
		'Entfernt den Download eines Eingriffs samt Dateien im Download-Programm.',
	'hermes.tool.scan_library': 'Lässt Jellyfin seine Bibliotheken neu einlesen.',
	'hermes.tool.answer_report':
		'Antwortet auf ein Problem, das jemand in Seerr gemeldet hat, mit den Worten aus dem Chat.',
	'hermes.tool.resolve_report': 'Markiert ein gemeldetes Problem in Seerr als erledigt.',
	'hermes.tool.put_off_decision': 'Stellt einen Eingriff für einige Stunden zurück.',
	'hermes.tool.pause_downloads':
		'Hält die Downloads der Filme und Serien in SABnzbd und qBittorrent an.',
	'hermes.tool.resume_downloads': 'Setzt die angehaltenen Downloads der Filme und Serien fort.',
	'hermes.tool.delete_title':
		'Löscht einen Film oder eine Serie aus Radarr oder Sonarr, auf Wunsch mit Dateien, erst nach Rückfrage.',

	'hermes.reports.title': 'Rückmeldungen an Hermes',
	'hermes.reports.text':
		'Filmarr meldet Hermes von selbst, was aus den Titeln wird: ein Film oder eine Staffel ist in Jellyfin, neue Folgen sind da, eine Anfrage wurde abgelehnt, ein Download ist fehlgeschlagen oder ein Dienst fällt aus. Hermes stellt die Nachricht in den Chat.',
	'hermes.reports.enabled': 'Rückmeldungen senden',
	'hermes.reports.enabled.hint':
		'Aus: Filmarr schickt Hermes nichts von selbst. Die Werkzeuge gehen trotzdem.',
	'hermes.reports.url': 'Webhook des Agenten',
	'hermes.reports.url.hint':
		'Die Route in Hermes, so wie Filmarr Hermes erreicht. Der Name am Ende ist der Name der Route.',
	'hermes.reports.all': 'Alle Anfragen melden',
	'hermes.reports.all.hint':
		'Aus: nur, was Hermes selbst angefragt hat oder wonach er gefragt wurde. An: jede Anfrage in Seerr, auch die anderer Personen.',
	'hermes.reports.test': 'Rückmeldung testen',
	'hermes.reports.warn.noUrl': 'Noch kein Webhook eingetragen: Filmarr weiß nicht, wohin.',
	'hermes.reports.warn.noSecret':
		'Noch kein Secret: unten eines erzeugen und in die Route in Hermes eintragen.',

	'hermes.route.title': 'Route in Hermes',
	'hermes.route.text':
		'Hermes nimmt Rückmeldungen nur signiert an. Filmarr signiert mit dem Secret der Route.',
	'hermes.route.snippet': 'Route in ~/.hermes/config.yaml',
	'hermes.route.withSecret': 'Das neue Secret steht schon drin.',
	'hermes.route.placeholder': 'Statt <SECRET> das Secret einsetzen.',
	'hermes.route.steps.1':
		'Ein Secret erzeugen und die Route kopieren, solange das Secret angezeigt wird.',
	'hermes.route.steps.2':
		'Die Route in ~/.hermes/config.yaml einfügen. Hat Hermes die Webhook-Plattform schon (etwa für AudioARR), nur den Block filmarr unter routes ergänzen.',
	'hermes.route.steps.3':
		'Hermes neu starten. Die Nachrichten gehen an den Raum aus MATRIX_HOME_ROOM.',
	'hermes.route.steps.4':
		'Oben als Webhook die Adresse der Route eintragen, etwa http://hermes:8644/webhooks/filmarr, „Rückmeldungen senden“ einschalten und speichern.',
	'hermes.route.steps.5': '„Rückmeldung testen“: Die Testnachricht muss im Chat ankommen.',

	'hermes.secret.set':
		'Ein Secret ist hinterlegt, verschlüsselt. Filmarr zeigt es nicht noch einmal.',
	'hermes.secret.none': 'Noch kein Secret. Ohne Secret schickt Filmarr keine Rückmeldungen.',
	'hermes.secret.create': 'Secret erzeugen',
	'hermes.secret.replace': 'Neues Secret erzeugen',
	'hermes.secret.replaceConfirm': 'Altes Secret ersetzen',
	'hermes.secret.replaceHint':
		'Hermes lehnt danach jede Rückmeldung ab, bis die Route das neue Secret hat.',
	'hermes.secret.keep': 'Behalten',
	'hermes.secret.created': 'Neues Secret. Jetzt kopieren, es wird nicht noch einmal angezeigt:'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
