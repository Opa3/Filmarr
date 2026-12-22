import { connectionKinds, type ConnectionState } from '#lib/api/connections.ts';
import { hasMessage } from '#lib/i18n/index.svelte.ts';
import { describe, expect, it } from 'vitest';
import { isFailing, kindTexts, stateView, summarize, summaryTone } from './kinds.ts';

function entry(state: ConnectionState, enabled = true) {
	return { state, enabled };
}

describe('kindTexts', () => {
	it('has both sentences for every kind', () => {
		for (const kind of connectionKinds) {
			expect(hasMessage(kindTexts[kind].purpose), kind).toBe(true);
			expect(hasMessage(kindTexts[kind].apiKey), kind).toBe(true);
		}
	});
});

describe('stateView', () => {
	it('shows a switched-off connection as such, whatever it was', () => {
		expect(stateView(entry('down', false))).toEqual({
			label: 'connections.state.off',
			tone: 'muted'
		});
	});

	it('gives each state a label and a tone', () => {
		expect(stateView(entry('ok')).tone).toBe('ok');
		expect(stateView(entry('unknown')).tone).toBe('busy');
		expect(stateView(entry('auth_failed'))).toEqual({
			label: 'connections.state.authFailed',
			tone: 'danger'
		});
		expect(stateView(entry('no_adapter')).label).toBe('connections.state.noAdapter');
	});
});

describe('summarize', () => {
	it('counts what stands, fails, waits and is off', () => {
		const summary = summarize([
			entry('ok'),
			entry('ok'),
			entry('down'),
			entry('unknown'),
			entry('no_adapter'),
			entry('down', false)
		]);

		expect(summary).toEqual({ total: 6, ok: 2, failing: 1, waiting: 2, off: 1 });
		expect(summaryTone(summary)).toBe('danger');
		expect(summaryTone(summarize([entry('ok')]))).toBe('ok');
		expect(summaryTone(summarize([]))).toBe('muted');
	});

	it('does not call a switched-off connection failing', () => {
		expect(isFailing(entry('auth_failed', false))).toBe(false);
		expect(isFailing(entry('auth_failed'))).toBe(true);
	});
});
