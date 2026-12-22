import type de from './settingsSearch.de.ts';

/** The search in the settings. See settingsSearch.de.ts. */
const messages: Record<keyof typeof de, string> = {
	'settingsSearch.label': 'Search the settings',
	'settingsSearch.placeholder': 'Find a setting, for example “category” or “quality”',
	'settingsSearch.none': 'No setting matches “{query}”.',
	'settingsSearch.noneOther': 'The settings of {name} have nothing on it either.',
	'settingsSearch.count': 'Hits: {count}',
	'settingsSearch.more': '{count} more. Type more words to narrow it down.',
	'settingsSearch.results': 'Hits of the search in the settings',
	'settingsSearch.kind.tab': 'Page of the settings',
	'settingsSearch.other.title': 'In the settings of {name}',
	'settingsSearch.other.open': 'Opens {name} in a new tab',
	'settingsSearch.other.not_set_up':
		'{name} is not connected yet (Settings → Connections), so its hits are missing.',
	'settingsSearch.other.unreachable': '{name} does not answer, so its hits are missing.',
	'settingsSearch.other.refused':
		'{name} refuses the API key (Settings → Connections), so its hits are missing.',
	'settingsSearch.other.outdated':
		'The version of {name} does not know this search yet, so its hits are missing.',
	'settingsSearch.other.invalid':
		'{name} answered with something that is no search, so its hits are missing.',

	'settingsSearch.switch.title': 'Search in the settings',
	'settingsSearch.switch.description':
		'The search field at the top of the settings always finds the settings of Filmarr. Here it can reach AudioARR as well.',
	'settingsSearch.switch.otherApp': 'Also search the settings of AudioARR',
	'settingsSearch.switch.otherAppHelp':
		'Hits from AudioARR appear below those of Filmarr, with a link there. Needs the connection to AudioARR (above) and an AudioARR version that knows this search. Off: AudioARR is not asked for it.'
};

export default messages;
