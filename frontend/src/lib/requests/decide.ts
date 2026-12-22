/** What the page says when a decision did not go through, in its own words. */
import type { DecisionProblem } from '#lib/api/requests.ts';
import type { Text } from '#lib/i18n/translate.ts';

export function decisionText(problem: DecisionProblem): Text {
	switch (problem.code) {
		case 'csrf':
			return { key: 'requests.decide.csrf' };
		case 'auth':
			return { key: 'requests.decide.auth' };
		case 'no_seerr':
			return { key: 'requests.decide.noSeerr' };
		case 'gone':
		case 'unknown_request':
			return { key: 'requests.decide.gone' };
		case 'refused':
			return problem.reason === 'wrong_state' || !problem.message
				? { key: 'requests.decide.decided' }
				: { key: 'requests.decide.refused', params: { message: problem.message } };
		case 'unreachable':
			return { key: 'requests.decide.unreachable' };
		default:
			return { key: 'requests.decide.failed' };
	}
}
