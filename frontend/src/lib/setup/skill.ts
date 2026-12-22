/**
 * The skill for Hermes (docs/hermes/SKILL.md), built into the page so that the setup assistant
 * hands out the version that belongs to this Filmarr. The Dockerfile copies the file next to the
 * frontend for the build.
 */
import text from '../../../../docs/hermes/SKILL.md?raw';

/** Where Hermes looks for it (docs/hermes.md). */
export const SKILL_PATH = '~/.hermes/skills/media/filmarr/SKILL.md';

/** `version:` from the head of a skill, `null` without one. */
export function skillVersion(skill: string): string | null {
	const head = /^---\r?\n([\s\S]*?)\r?\n---/.exec(skill);
	const found = head ? /^version:\s*["']?([^\s"']+)["']?\s*$/m.exec(head[1]) : null;
	return found ? found[1] : null;
}

export const skill = { text, version: skillVersion(text) };
