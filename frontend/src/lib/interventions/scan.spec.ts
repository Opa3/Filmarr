import { describe, expect, it } from 'vitest';
import type { ScanProgress } from '#lib/api/interventions.ts';
import { scanMessage, scanning } from './scan.ts';

const progress = (phase: ScanProgress['phase'], ok: boolean | null = null): ScanProgress => ({
	phase,
	share: null,
	finished_at: null,
	ok
});

describe('scanning', () => {
	it('asks again as long as a scan is on its way', () => {
		expect(scanning([{ progress: null }, { progress: progress('running') }])).toBe(true);
		expect(scanning([{ progress: progress('reading', true) }])).toBe(true);
	});

	it('leaves the page alone without a scan and after its end', () => {
		expect(scanning([{ progress: null }, { progress: progress('over', true) }])).toBe(false);
	});
});

describe('scanMessage', () => {
	it('names the phase while the scan is on its way', () => {
		expect(scanMessage(progress('running'))).toBe('interventions.scan.running');
	});

	it('tells a finished scan from a stopped one', () => {
		expect(scanMessage(progress('over', true))).toBe('interventions.scan.missing');
		expect(scanMessage(progress('over'))).toBe('interventions.scan.missing');
		expect(scanMessage(progress('over', false))).toBe('interventions.scan.stopped');
	});
});
