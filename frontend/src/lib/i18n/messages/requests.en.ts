import type de from './requests.de.ts';

const messages: Record<keyof typeof de, string> = {
	'requests.nav': 'Requests',
	'requests.title': 'Requests',
	'requests.count': 'Requests: {total}',
	'requests.only': 'State',
	'requests.only.all': 'All',
	'requests.only.waiting': 'Waiting',
	'requests.only.working': 'Underway',
	'requests.only.there': 'There',
	'requests.only.problem': 'Problem',
	'requests.person': 'By {person}',
	'requests.person.filter': 'Only requests by {person}',
	'requests.person.clear': 'Show everybody',
	'requests.by': 'by',
	'requests.decidedBy': 'decided by {person}',
	'requests.auto': 'automatically from the watchlist',
	'requests.more': 'Show more ({shown} of {total})',
	'requests.error': 'The requests could not be loaded.',
	'requests.reset': 'Reset filters',
	'requests.none.title': 'No matching request',
	'requests.none.text': 'There is no request with these filters.',
	'requests.empty.title': 'No requests yet',
	'requests.empty.text':
		'As soon as somebody requests a film or a series in Seerr, the request shows up here, with the person and where it stands.',

	'requests.status.pending': 'Awaiting approval',
	'requests.status.approved': 'Approved',
	'requests.status.declined': 'Declined',
	'requests.status.failed': 'Failed',
	'requests.status.completed': 'Done',

	'requests.decide.approve': 'Approve',
	'requests.decide.approveTitle': 'Approve “{name}”',
	'requests.decide.decline': 'Decline',
	'requests.decide.declineTitle': 'Decline “{name}”',
	'requests.decide.declineNow': 'Decline now',
	'requests.decide.cancel': 'Cancel',
	'requests.decide.reason': 'Reason (kept in Filmarr’s history)',
	'requests.decide.reasonPlaceholder': 'For example: we have it already',
	'requests.decide.csrf':
		'Seerr accepts no change from outside while its CSRF protection is on. Turn it off in Seerr under Settings, Network, or decide there.',
	'requests.decide.auth': 'Seerr does not let Filmarr in. Check the API key in the connections.',
	'requests.decide.noSeerr': 'There is no connection to Seerr.',
	'requests.decide.gone': 'This request no longer exists in Seerr.',
	'requests.decide.decided': 'The request no longer waits; somebody has decided it already.',
	'requests.decide.refused': 'Seerr says no: {message}',
	'requests.decide.unreachable': 'Seerr cannot be reached right now.',
	'requests.decide.failed': 'That did not go through. Try again in a moment.'
};

export default messages;
