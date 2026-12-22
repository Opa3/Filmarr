/** "Jellyfin scannen lassen": where the scan an intervention asked for stands. */
import type { Intervention, ScanProgress } from '#lib/api/interventions.ts';
import type { MessageKey } from '#lib/i18n/translate.ts';

/** How often a page asks again while a scan is on its way: no event tells how far it is. */
export const SCAN_POLL_MS = 4_000;

/** Whether one of these still waits for a scan, so that the page has to ask again. */
export function scanning(items: readonly Pick<Intervention, 'progress'>[]): boolean {
	return items.some((item) => item.progress !== null && item.progress.phase !== 'over');
}

export function scanMessage(progress: ScanProgress): MessageKey {
	if (progress.phase !== 'over') return `interventions.scan.${progress.phase}`;
	return progress.ok === false ? 'interventions.scan.stopped' : 'interventions.scan.missing';
}
