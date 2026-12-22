import { describe, expect, it } from 'vitest';
import { skill, skillVersion } from './skill.ts';

describe('skill', () => {
	it('is the skill from the docs, with its version', () => {
		expect(skill.text).toMatch(/^---\nname: filmarr\n/);
		expect(skill.version).toMatch(/^\d+\.\d+\.\d+$/);
	});

	it('reads the version from the head only', () => {
		expect(skillVersion('---\nname: x\nversion: "2.0.1"\n---\nversion: 9')).toBe('2.0.1');
		expect(skillVersion('---\nname: x\n---\nversion: 9')).toBeNull();
		expect(skillVersion('no head')).toBeNull();
	});
});
