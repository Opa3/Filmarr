/** How the release picker shows a hit of the interactive search. */
import type { ReleaseHit } from '#lib/api/interventions.ts';
import type { Text } from '#lib/i18n/translate.ts';

/**
 * Loadable before blocked, the ones the service would take first, then by the service's own
 * score; otherwise in the order the service gave.
 */
export function sortHits(hits: readonly ReleaseHit[]): ReleaseHit[] {
	const rank = (hit: ReleaseHit): number => (!hit.download_allowed ? 2 : hit.approved ? 0 : 1);
	return hits
		.map((hit, index) => ({ hit, index }))
		.sort(
			(a, b) =>
				rank(a.hit) - rank(b.hit) ||
				b.hit.custom_format_score - a.hit.custom_format_score ||
				a.index - b.index
		)
		.map(({ hit }) => hit);
}

/** Quality, languages, indexer and protocol, as far as known. */
export function hitMeta(hit: ReleaseHit): string[] {
	const parts = [
		hit.quality,
		hit.languages.length > 0 ? hit.languages.join(', ') : null,
		hit.indexer,
		hit.protocol === 'usenet' ? 'Usenet' : hit.protocol === 'torrent' ? 'Torrent' : hit.protocol
	];
	return [...new Set(parts.filter((part): part is string => !!part))];
}

/** "5 h alt" below two days, "12 Tage alt" above; `null`: unknown. */
export function ageText(hit: Pick<ReleaseHit, 'age_hours'>): Text | null {
	if (hit.age_hours === null) return null;
	if (hit.age_hours < 48) {
		return { key: 'interventions.releases.age', params: { hours: Math.round(hit.age_hours) } };
	}
	return {
		key: 'interventions.releases.ageDays',
		params: { days: Math.round(hit.age_hours / 24) }
	};
}
