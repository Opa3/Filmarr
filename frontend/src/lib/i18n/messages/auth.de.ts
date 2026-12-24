/** Login page, "no access", and the page "Anmeldung" of the settings. */
const messages = {
	'auth.username': 'Benutzername',
	'auth.password': 'Passwort',
	'auth.passwordRepeat': 'Passwort wiederholen',
	'auth.passwordRules': 'Mindestens 10 Zeichen.',
	'auth.login.title': 'Anmelden',
	'auth.login.submit': 'Anmelden',
	'auth.login.withProvider': 'Mit {provider} anmelden',
	'auth.login.local': 'oder mit dem lokalen Admin-Zugang',
	'auth.setup.title': 'Filmarr einrichten',
	'auth.setup.intro':
		'Lege den Admin-Zugang an. Er bleibt als Notzugang, auch wenn du dich später über Keycloak anmeldest.',
	'auth.setup.code': 'Einrichtungscode',
	'auth.setup.codeHint': 'Steht beim Start im Log von Filmarr, zum Beispiel: docker logs filmarr',
	'auth.setup.submit': 'Zugang anlegen',
	'auth.logout': 'Abmelden',

	'auth.noAccess.title': 'Kein Zugriff',
	'auth.noAccess.text':
		'Die Anmeldung bei {provider} hat geklappt, aber dein Konto ist in Filmarr weder als Admin noch als Leser zugeordnet. Wer Filmarr verwaltet, kann das in den Einstellungen im Reiter „Anmeldung“ ändern.',
	'auth.noAccess.other': 'Mit dem lokalen Admin-Zugang anmelden',

	'auth.error.invalid_credentials': 'Benutzername oder Passwort ist falsch.',
	'auth.error.invalid_setup_code': 'Der Einrichtungscode stimmt nicht.',
	'auth.error.invalid_password': 'Das Passwort muss 10 bis 256 Zeichen haben.',
	'auth.error.invalid_username': 'Bitte einen gültigen Benutzernamen eingeben.',
	'auth.error.throttled': 'Zu viele Fehlversuche. Bitte in {seconds} Sekunden erneut versuchen.',
	'auth.error.setup_done': 'Der Admin-Zugang ist schon eingerichtet.',
	'auth.error.setup_required': 'Der Admin-Zugang ist noch nicht eingerichtet.',
	'auth.error.lockout':
		'Mit dieser Zuordnung wäre dein eigenes Konto kein Admin mehr. Es bleibt deshalb bei der bisherigen.',
	'auth.error.mismatch': 'Die Passwörter stimmen nicht überein.',
	'auth.error.oidc_disabled': 'Die Anmeldung über Keycloak ist nicht eingerichtet.',
	'auth.error.oidc_unavailable': 'Der Anmeldedienst ist gerade nicht erreichbar.',
	'auth.error.oidc_state':
		'Die Anmeldung ist abgelaufen oder wurde in einem anderen Fenster begonnen. Bitte erneut versuchen.',
	'auth.error.oidc_token': 'Die Antwort des Anmeldedienstes war ungültig.',
	'auth.error.oidc_forbidden':
		'Dein Konto ist in Filmarr weder als Admin noch als Leser zugeordnet.',
	'auth.error.oidc_denied': 'Die Anmeldung wurde abgebrochen.',
	'auth.error.oidc_provider': 'Der Anmeldedienst hat einen Fehler gemeldet.',
	'auth.error.sign_in_again': 'Das wurde nicht geändert: Die Anmeldung ist dafür zu lange her.',
	'auth.signInAgain':
		'Für diese Änderung bitte noch einmal anmelden: Die letzte Anmeldung über Keycloak ist länger als 10 Minuten her. Danach die Änderung wiederholen.',
	'auth.signInAgain.now': 'Neu anmelden',
	'auth.signInAgain.later': 'Nicht jetzt',
	'auth.error.unknown': 'Das hat nicht geklappt.',

	'security.oidc.title': 'Keycloak (OpenID Connect)',
	'security.oidc.text':
		'Der normale Weg in Filmarr. Beim Einrichten erst eintragen und testen, dann darunter festlegen, wer herein darf, und zuletzt einschalten.',
	'security.oidc.enabled': 'Anmeldung über Keycloak einschalten',
	'security.oidc.noMapping':
		'Noch ist niemand zugeordnet. Ohne Zuordnung kommt über Keycloak niemand herein.',
	'security.oidc.issuer': 'Aussteller (Issuer-URL)',
	'security.oidc.issuerHint': 'Bei Keycloak: https://<host>/realms/<realm>',
	'security.oidc.clientId': 'Client-ID',
	'security.oidc.clientSecret': 'Client-Secret',
	'security.oidc.providerName': 'Name auf dem Anmeldeknopf',
	'security.oidc.usernameClaim': 'Claim für den Benutzernamen',
	'security.oidc.usernameClaimHint':
		'Fehlt er im ID-Token, nimmt Filmarr die E-Mail-Adresse und zuletzt die Keycloak-ID.',
	'security.oidc.autoRedirect': 'Anmeldeseite direkt zu Keycloak weiterleiten',
	'security.oidc.autoRedirectHint':
		'Das Formular für den lokalen Zugang bleibt unter /login?local erreichbar.',
	'security.oidc.logoutAtProvider': 'Beim Abmelden auch bei Keycloak abmelden',
	'security.oidc.logoutAtProviderHint':
		'Dafür in Keycloak beim Client unter „Valid post logout redirect URIs“ die Anmeldeseite von Filmarr eintragen (unten).',
	'security.oidc.redirectUri': 'Redirect-URI, in Keycloak unter „Valid redirect URIs“ eintragen',
	'security.oidc.postLogoutUri':
		'Anmeldeseite, in Keycloak unter „Valid post logout redirect URIs“ eintragen',
	'security.oidc.addressHint':
		'Stimmen die beiden Adressen nicht, zum Beispiel hinter einem Reverse-Proxy, dann unter Allgemein die Adresse von Filmarr eintragen.',
	'security.oidc.addressLink': 'Zu Allgemein',

	'security.roles.title': 'Wer darf herein?',
	'security.roles.text':
		'Nur wer hier zugeordnet ist, kommt über Keycloak herein. Alle anderen sehen „Kein Zugriff“. Admins dürfen alles. Leser sehen Übersicht, Titel, Anfragen, Kalender, Aktivität, Eingriffe, Untertitel und Statistik, ändern aber nichts; Wiedergaben, Aufräumen, System und Einstellungen sehen sie nicht. Trifft ein Konto eine Admin- und eine Leser-Zeile, ist es Admin. Der lokale Zugang und der API-Key sind immer Admin. Änderungen gelten sofort, auch für angemeldete Konten.',
	'security.roles.help':
		'Gruppen kommen aus dem Claim groups, Rollen aus realm_access und resource_access. Beides muss im ID-Token stehen (beim Mapper in Keycloak „Add to ID token“ einschalten).',
	'security.roles.source': 'Art',
	'security.roles.source.group': 'Gruppe',
	'security.roles.source.role': 'Keycloak-Rolle',
	'security.roles.value': 'Name in Keycloak',
	'security.roles.role': 'Rolle in Filmarr',
	'security.roles.role.admin': 'Admin',
	'security.roles.role.reader': 'Leser',
	'security.roles.add': 'Zeile hinzufügen',
	'security.roles.remove': 'Zeile entfernen',
	'security.roles.empty': 'Keine Zuordnung: Über Keycloak kommt niemand herein.',
	'security.roles.error.value': 'Bitte den Namen der Gruppe oder Rolle eintragen.',
	'security.roles.error.duplicate': 'Diese Zeile gibt es schon.',

	'security.account.title': 'Lokaler Admin-Zugang',
	'security.account.text':
		'Notzugang mit dem Benutzernamen {name}, falls Keycloak nicht erreichbar ist.',
	'security.account.current': 'Aktuelles Passwort',
	'security.account.new': 'Neues Passwort',
	'security.account.repeat': 'Neues Passwort wiederholen',
	'security.account.submit': 'Passwort ändern',
	'security.account.changed': 'Passwort geändert. Alle anderen Sitzungen sind abgemeldet.',
	'security.account.oidcHint':
		'Du bist über {provider} angemeldet und brauchst das bisherige Passwort nicht.',

	'security.apiKey.title': 'API-Key',
	'security.apiKey.text':
		'Für Skripte und andere Dienste, im Header X-Api-Key. Filmarr zeigt den Key nur direkt nach dem Erzeugen an.',
	'security.apiKey.none': 'Es ist kein API-Key angelegt.',
	'security.apiKey.set': 'Ein API-Key ist angelegt.',
	'security.apiKey.create': 'API-Key erzeugen',
	'security.apiKey.replace': 'Neuen API-Key erzeugen',
	'security.apiKey.replaceConfirm': 'Ja, den alten ersetzen',
	'security.apiKey.replaceHint': 'Der bisherige API-Key funktioniert danach nicht mehr.',
	'security.apiKey.delete': 'API-Key löschen',
	'security.apiKey.deleteConfirm': 'Ja, löschen',
	'security.apiKey.deleteHint': 'Wer den API-Key benutzt, kommt danach nicht mehr herein.',
	'security.apiKey.keep': 'Behalten',
	'security.apiKey.created': 'Neuer API-Key. Jetzt kopieren, er wird nicht noch einmal angezeigt:',

	'security.sessions.title': 'Sitzungen',
	'security.sessions.text': 'Meldet alle Browser ab, außer diesem.',
	'security.sessions.revoke': 'Überall abmelden',
	'security.sessions.revoked': 'Alle anderen Sitzungen sind abgemeldet.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
