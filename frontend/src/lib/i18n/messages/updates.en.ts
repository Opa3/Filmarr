import type de from './updates.de.ts';

/** The hint for new versions. See updates.de.ts. */
const messages: Record<keyof typeof de, string> = {
	'updates.title': 'Updates',
	'updates.text': 'Whether a newer version of Filmarr exists, with what is new.',
	'updates.settings': 'Settings',
	'updates.check': 'Check now',
	'updates.checking': 'Checking …',
	'updates.failed': 'The updates could not be looked up.',
	'updates.nav': 'Update {version}',
	'updates.nav.title': 'Filmarr {version} is out. Shows what is new.',

	'updates.off.title': 'The update hint is off',
	'updates.off.text':
		'Filmarr then does not ask GitHub. Switch it on in Settings under Connections.',

	'updates.status.needs_token':
		'GitHub does not show the repository. If it is private, Filmarr needs a token that may read it.',
	'updates.status.token_rejected':
		'GitHub refused the token. It is wrong, expired or may not read this repository.',
	'updates.status.rate_limited':
		'GitHub is not taking requests right now (limit reached). Check again later or enter a token.',
	'updates.status.unreachable': 'GitHub cannot be reached from Filmarr.',
	'updates.status.invalid': 'GitHub answered in a way Filmarr does not understand.',

	'updates.upToDate': 'Filmarr is up to date ({version}).',
	'updates.checked': 'Checked {when}',
	'updates.unknownVersion':
		'The running version ({version}) is not a release version, so nothing is compared. Newest version on GitHub: {latest}.',

	'updates.available': 'Filmarr {version} is out',
	'updates.installed': 'Installed is {version}',
	'updates.published': 'published {when}',

	'updates.how.title': 'How to update',
	'updates.how.compose': 'In the compose entry of {service}, set this line',
	'updates.how.start': 'Then restart it (YAMS)',
	'updates.how.docker': 'Without YAMS: {command}',
	'updates.how.note':
		'On start Filmarr makes a copy of the database before any change to it. What changed is listed below.',
	'updates.changes': 'What is new',
	'updates.noNotes': 'This version has no description.',
	'updates.openRelease': 'View on GitHub',

	'updates.settings.title': 'Update hint',
	'updates.settings.text':
		'Filmarr asks GitHub whether a newer version exists and shows it in the top bar and on the System page, with what is new and the line for the compose entry. Nothing is installed.',
	'updates.settings.enabled': 'Point out new versions',
	'updates.settings.enabled.hint':
		'Off: Filmarr does not ask GitHub. On: at most every six hours; "Check now" on the System page asks at once.',
	'updates.settings.token': 'GitHub token (optional)',
	'updates.settings.token.hint':
		'Not needed for a public repository. Only if the repository is private or GitHub limits requests without a token: on GitHub under Settings → Developer settings → Fine-grained tokens, create one for Opa3/Filmarr only, with the permission "Contents: Read-only". It goes to api.github.com only.'
};

export default messages;
