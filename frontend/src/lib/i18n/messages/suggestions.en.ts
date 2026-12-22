const messages = {
	'suggestions.nav': 'Suggestions',
	'suggestions.title': 'Suggestions',
	'suggestions.note': 'What you could watch next, from what you have watched.',
	'suggestions.off.title': 'Suggestions are switched off',
	'suggestions.off.text':
		'They need an AI provider and the "Suggestions" switch under Settings → AI.',
	'suggestions.off.link': 'To the settings',
	'suggestions.form.title': 'What would you like?',
	'suggestions.form.text':
		'The AI looks at what was watched and makes suggestions. It decides nothing: only what you click is requested.',
	'suggestions.scope': 'From where',
	'suggestions.scope.new': 'New for you',
	'suggestions.scope.library': 'From the library',
	'suggestions.kind': 'What',
	'suggestions.kind.any': 'Both',
	'suggestions.kind.movie': 'Films',
	'suggestions.kind.series': 'Series',
	'suggestions.person': 'For whom',
	'suggestions.person.all': 'Everyone together',
	'suggestions.person.nothing': 'nothing watched yet',
	'suggestions.person.none':
		'The accounts of Jellyfin show up here once Filmarr has read playbacks (Settings → Playbacks).',
	'suggestions.wish': 'In your own words (optional)',
	'suggestions.wish.placeholder': 'We are having a party, suggest something funny.',
	'suggestions.wish.hint':
		'The sentence counts more than the history. Without one the AI goes by what was watched alone.',
	'suggestions.ask': 'Get suggestions',
	'suggestions.asking': 'One moment …',
	'suggestions.asking.text': 'The AI is thinking, this can take half a minute.',
	'suggestions.failed': 'That did not work.',
	'suggestions.result.title': 'Suggestions',
	'suggestions.result.none':
		'Nothing that still fits: everything the AI named is there already, requested or watched. Ask differently or try again later.',
	'suggestions.understood': 'Understood as: {text}',
	'suggestions.history': 'The AI looked at {count} watched titles.',
	'suggestions.audiobooks': 'Plus {count} audiobooks listened to in AudioARR.',
	'suggestions.leftOut':
		'{count} more suggestions were dropped: not found in Seerr, there already, requested already or watched already.',
	'suggestions.based': 'Fits: {titles}',
	'suggestions.open': 'Open',
	'suggestions.request': 'Request',
	'suggestions.request.busy': 'Requesting …',
	'suggestions.request.done': 'Requested',
	'suggestions.request.waiting': 'Requested, waiting for approval in Seerr ({reason})',
	'suggestions.request.available': 'Is in Jellyfin already',
	'suggestions.request.already_requested': 'Is requested already',
	'suggestions.request.nothing_to_request': 'There is nothing new to fetch',
	'suggestions.settings.title': 'Suggestions',
	'suggestions.settings.text':
		'The page "Suggestions": films and series from the history and from your own words. It uses the provider above and is off after the installation.',
	'suggestions.settings.enabled': 'Switch on suggestions',
	'suggestions.settings.enabled.hint':
		'Shows the page in the navigation. A call costs by the limits above; it runs only when somebody asks on the page.',
	'suggestions.settings.count': 'Suggestions per call',
	'suggestions.settings.count.hint':
		'The AI is asked for twice as many, because some drop out afterwards (not found, there already, requested already).',
	'suggestions.settings.history': 'Watched titles the AI knows',
	'suggestions.settings.history.hint':
		'The titles watched last go to the AI as the taste. More makes the answer better and the call dearer.'
};

export default messages;
