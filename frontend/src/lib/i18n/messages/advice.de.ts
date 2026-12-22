/** „Rat der KI“ bei einem Eingriff (FP-23.2). */
const messages = {
	'advice.settings.title': 'Rat der KI bei Eingriffen',
	'advice.settings.text':
		'Bei einem Eingriff, bei dem die Wahl nicht eindeutig ist (Import blockiert, Download fehlgeschlagen oder hängend, nichts gefunden), kann die KI sagen, welche Möglichkeit sie nähme. Sie macht nur einen Vorschlag: Ausgeführt wird, was du anklickst.',
	'advice.settings.enabled': 'Rat der KI einschalten',
	'advice.settings.enabled.hint':
		'Die KI wird nur gefragt, wenn du bei einem Eingriff auf „Rat der KI“ drückst, nie von selbst. Sie braucht einen KI-Anbieter (oben).',
	'advice.ask': 'Rat der KI',
	'advice.ask.help':
		'Die KI sagt, welche Möglichkeit sie wählen würde, und warum. Sie führt nichts aus.',
	'advice.asking': 'Die KI denkt nach …',
	'advice.again': 'Noch einmal fragen',
	'advice.failed': 'Die KI konnte nicht raten.',
	'advice.title': 'Rat der KI',
	'advice.recommends': 'Sie würde „{option}“ wählen.',
	'advice.confidence.high': 'ziemlich sicher',
	'advice.confidence.medium': 'wahrscheinlich',
	'advice.confidence.low': 'unsicher',
	'advice.unsure': 'Die KI ist unsicher, welche Möglichkeit passt. Ihre Gedanken dazu:',
	'advice.marker': 'Rat der KI: diese Möglichkeit'
};

export default messages;

declare module '../catalog.ts' {
	interface MessageCatalog extends Record<keyof typeof messages, string> {}
}
