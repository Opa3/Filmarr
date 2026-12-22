/** Die Suche in den Einstellungen (docs/einstellungen.md): Suchfeld, Treffer und der Schalter. */
const messages = {
	'settingsSearch.label': 'Einstellungen durchsuchen',
	'settingsSearch.placeholder': 'Einstellung suchen, zum Beispiel „Kategorie“ oder „Qualität“',
	'settingsSearch.none': 'Zu „{query}“ gibt es keine Einstellung.',
	'settingsSearch.noneOther': 'Auch in den Einstellungen von {name} steht dazu nichts.',
	'settingsSearch.count': 'Treffer: {count}',
	'settingsSearch.more': 'Es gibt noch {count} weitere. Mit mehr Wörtern wird die Suche genauer.',
	'settingsSearch.results': 'Treffer der Suche in den Einstellungen',
	'settingsSearch.kind.tab': 'Seite der Einstellungen',
	'settingsSearch.other.title': 'In den Einstellungen von {name}',
	'settingsSearch.other.open': 'Öffnet {name} in einem neuen Tab',
	'settingsSearch.other.not_set_up':
		'{name} ist noch nicht verbunden (Einstellungen → Verbindungen), darum fehlen die Treffer von dort.',
	'settingsSearch.other.unreachable': '{name} antwortet nicht, darum fehlen die Treffer von dort.',
	'settingsSearch.other.refused':
		'{name} lehnt den API-Key ab (Einstellungen → Verbindungen), darum fehlen die Treffer von dort.',
	'settingsSearch.other.outdated':
		'Die Version von {name} kennt diese Suche noch nicht, darum fehlen die Treffer von dort.',
	'settingsSearch.other.invalid':
		'{name} hat mit etwas geantwortet, das keine Suche ist, darum fehlen die Treffer von dort.',

	'settingsSearch.switch.title': 'Suche in den Einstellungen',
	'settingsSearch.switch.description':
		'Das Suchfeld oben in den Einstellungen findet immer die Einstellungen von Filmarr. Hier lässt es sich auf AudioARR ausdehnen.',
	'settingsSearch.switch.otherApp': 'Auch in den Einstellungen von AudioARR suchen',
	'settingsSearch.switch.otherAppHelp':
		'Treffer aus AudioARR stehen unter denen von Filmarr, mit einem Link dorthin. Braucht die Verbindung zu AudioARR (oben) und eine AudioARR-Version, die diese Suche kennt. Aus: AudioARR wird dafür nicht gefragt.'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
