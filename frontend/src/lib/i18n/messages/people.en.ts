import type de from './people.de.ts';

const messages: Record<keyof typeof de, string> = {
	'people.tab': 'People',
	'people.error': 'The people could not be loaded.',
	'people.intro':
		'A person brings their accounts in Seerr, Jellyfin and Filmarr together. Requests and playbacks then show their name instead of the single accounts.',

	'people.kind.seerr': 'Seerr',
	'people.kind.jellyfin': 'Jellyfin',
	'people.kind.login': 'Login',
	'people.kind.chat': 'Chat',
	'people.account.gone': 'gone',
	'people.account.admin': 'Admin',
	'people.account.local': 'local',
	'people.account.oidc': 'Keycloak',
	'people.account.remove': 'Remove {account}',

	'people.suggestions.title': 'Suggestions',
	'people.suggestions.text':
		'These accounts seem to belong together. Accept makes the person, Adjust opens it for changes.',
	'people.suggestion.new': 'New person',
	'people.suggestion.add': 'Add to {name}',
	'people.suggestion.reason.seerr_jellyfin': 'Seerr knows the Jellyfin account',
	'people.suggestion.reason.email': 'same e-mail address in Seerr and Keycloak',
	'people.suggestion.reason.name': 'same name for the login and in Jellyfin',
	'people.suggestion.accept': 'Accept',
	'people.suggestion.adjust': 'Adjust',

	'people.list.title': 'People',
	'people.list.text': 'Every account belongs to one person at most.',
	'people.list.add': 'Add person',
	'people.list.empty.title': 'No people yet',
	'people.list.empty.text':
		'Add a person or accept a suggestion. Without people Filmarr shows the names of the accounts.',
	'people.list.noAccounts': 'No accounts',
	'people.edit': 'Edit',
	'people.delete': 'Remove',
	'people.deleteConfirm': 'Really remove',
	'people.keep': 'Keep',
	'people.deleteHint':
		'Filmarr only forgets who belongs together. The accounts in Seerr, Jellyfin and Keycloak stay.',

	'people.editor.new': 'New person',
	'people.editor.edit': 'Edit {name}',
	'people.editor.text': 'Name and accounts. An account of another person is greyed out.',
	'people.editor.name': 'Name',
	'people.editor.accounts': 'Accounts',
	'people.editor.none': 'No account yet.',
	'people.editor.add': 'Add an account',
	'people.editor.choose': 'Choose an account …',
	'people.editor.taken': '{account} (belongs to {person})',
	'people.editor.chat': 'Name in the chat',
	'people.editor.chat.hint':
		'How Hermes names the person, for example the Matrix id @anna:example.org.',
	'people.editor.chat.add': 'Add',
	'people.editor.seerrMissing': 'Seerr is not connected, its accounts are missing from the list.',
	'people.editor.seerrError':
		'Seerr did not answer, its accounts are missing from the list: {message}',
	'people.editor.cancel': 'Cancel',
	'people.editor.save': 'Save',
	'people.editor.saving': 'Saving …',

	'people.editor.hermes': 'Through Hermes',
	'people.hermes.none': 'Nothing',
	'people.hermes.request': 'Search and request',
	'people.hermes.admin': 'Everything, like an admin',
	'people.hermes.none.hint': 'Hermes refuses everything the person writes.',
	'people.hermes.request.hint':
		'Requests under their own Seerr account, with its rights in Seerr. Sees and cancels only their own requests; no interventions, no deleting, no reports.',
	'people.hermes.admin.hint':
		'Everything Hermes can do. Requests are approved at once; interventions and deleting only with their switches under Hermes.',
	'people.hermes.off': 'Applies once “Tell people apart” is on under Settings → Hermes.',
	'people.hermes.badge.request': 'Hermes: request',
	'people.hermes.badge.admin': 'Hermes: everything',
	'people.hermes.noAdmin':
		'“Tell people apart” is on, but no person with a name in the chat may do everything through Hermes. Hermes then refuses your messages as well.',

	'people.problem.taken': '{account} belongs to {person} already.',
	'people.problem.invalid': 'An account does not fit its kind: {message}',
	'people.problem.other': 'That did not work: {message}'
};

export default messages;
