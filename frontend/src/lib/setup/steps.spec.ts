import { connectionKinds } from '#lib/api/connections.ts';
import de from '#lib/i18n/messages/setup.de.ts';
import en from '#lib/i18n/messages/setup.en.ts';
import { describe, expect, it } from 'vitest';
import { setupSteps, stepIndex, stepProgress, stepSearch } from './steps.ts';

describe('setup steps', () => {
	it('connect every kind of service exactly once', () => {
		const kinds = setupSteps.flatMap((step) => step.kinds ?? []);
		// Tdarr only serves the optional converting: the assistant leaves it to "Verbindungen".
		const needed = connectionKinds.filter((kind) => kind !== 'tdarr');
		expect([...kinds].sort()).toEqual(needed.sort());
	});

	it('begin with the welcome and end with the summary', () => {
		expect(setupSteps[0].id).toBe('welcome');
		expect(setupSteps.at(-1)?.id).toBe('done');
		expect(new Set(setupSteps.map((step) => step.id)).size).toBe(setupSteps.length);
	});

	it('have their texts in both languages', () => {
		for (const step of setupSteps) {
			for (const key of [step.label, step.title, step.text]) {
				expect(de[key as keyof typeof de], key).toBeTruthy();
				expect(en[key as keyof typeof en], key).toBeTruthy();
			}
		}
	});

	it('are found by the name in the address', () => {
		expect(stepIndex('radarr')).toBe(2);
		expect(stepIndex(null)).toBe(0);
		expect(stepIndex('nonsense')).toBe(0);
		expect(stepSearch('welcome')).toBe('');
		expect(stepSearch('downloads')).toBe('?step=downloads');
	});

	it('say how far a step is', () => {
		const downloads = setupSteps[stepIndex('downloads')];
		expect(stepProgress(downloads, [])).toBe('open');
		expect(stepProgress(downloads, [{ kind: 'sabnzbd' }])).toBe('some');
		expect(stepProgress(downloads, [{ kind: 'qbittorrent' }, { kind: 'sabnzbd' }])).toBe('done');
		expect(stepProgress(setupSteps[0], [{ kind: 'seerr' }])).toBeNull();
	});
});
