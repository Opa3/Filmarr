/**
 * The events of interventions in the history of a title (`problem.*`, the `action.*` an option
 * leaves behind, and a deletion), in the language of the page.
 */
import type { HistoryEntry } from '#lib/api/titles.ts';
import type { Tone } from '#lib/components/tone.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';
import type { Described } from '#lib/titles/history.ts';

const problemEvents: Record<string, Tone> = {
	'problem.opened': 'warn',
	'problem.reopened': 'warn',
	'problem.resolved': 'ok',
	'problem.snoozed': 'muted',
	'problem.dismissed': 'muted',
	'problem.healed': 'busy'
};

const actionEvents: Record<string, Tone> = {
	'action.import_started': 'busy',
	'action.import_retried': 'busy',
	'action.release_grabbed': 'busy',
	'action.download_removed': 'muted',
	'action.search_started': 'busy',
	'action.file_replaced': 'busy',
	'action.release_unblocked': 'muted',
	'action.library_scanned': 'busy',
	'action.subtitles_searched': 'busy',
	'action.subtitle_downloaded': 'busy',
	'action.indexer_tested': 'busy',
	'action.issue_commented': 'busy',
	'action.issue_resolved': 'ok',
	'action.request_retried': 'busy',
	'action.request_approved': 'busy',
	'action.request_declined': 'muted',
	'action.title_deleted': 'muted',
	'action.seasons_deleted': 'muted'
};

/** The service a deletion went to, by the name the page shows. */
const services: Record<string, string> = { radarr: 'Radarr', sonarr: 'Sonarr' };

/** `null`: not an event of an intervention, or one this page has no words for. */
export function describeIntervention(
	entry: Pick<HistoryEntry, 'event_type' | 'data'>
): Described | null {
	const type = entry.event_type;
	const release = typeof entry.data.release === 'string' ? entry.data.release : null;
	const detail = release ? [release] : [];
	if (type in problemEvents) {
		return {
			text: { key: `interventions.event.${type}` as MessageKey },
			tone: problemEvents[type],
			detail
		};
	}
	if (type === 'action.title_deleted') {
		const service = services[String(entry.data.service)] ?? 'Radarr/Sonarr';
		const path = typeof entry.data.path === 'string' ? [entry.data.path] : [];
		return {
			text: {
				key: entry.data.files
					? 'interventions.event.action.title_deleted.files'
					: 'interventions.event.action.title_deleted',
				params: { service }
			},
			tone: actionEvents[type],
			detail: path
		};
	}
	if (type === 'action.seasons_deleted') {
		const seasons = Array.isArray(entry.data.seasons) ? entry.data.seasons.join(', ') : '';
		return {
			text: {
				key:
					entry.data.files === false
						? 'interventions.event.action.seasons_deleted.failed'
						: 'interventions.event.action.seasons_deleted',
				params: { seasons }
			},
			tone: entry.data.files === false ? 'warn' : actionEvents[type],
			detail: []
		};
	}
	if (type === 'action.file_replaced' && entry.data.search === false) {
		return {
			text: { key: 'interventions.event.action.file_replaced.failed' },
			tone: 'warn',
			detail
		};
	}
	if (type in actionEvents) {
		return {
			text: { key: `interventions.event.${type}` as MessageKey },
			tone: actionEvents[type],
			detail
		};
	}
	return null;
}
