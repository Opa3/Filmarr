/**
 * The state behind a label, as a colour: `busy` (Filmarr or a service is working), `ok` (there),
 * `warn` (waits on a person), `danger` (a problem), `muted` (nothing to say).
 */
export type Tone = 'busy' | 'ok' | 'warn' | 'danger' | 'muted';

/** The dot of a status tag (`StatusBadge`): the state as a colour, next to a label in the text colour. */
export const toneDot: Record<Tone, string> = {
	busy: 'bg-info',
	ok: 'bg-ok',
	warn: 'bg-warn',
	danger: 'bg-danger',
	muted: 'bg-fg-faint'
};

/** Text in the colour of a state, for a short word that is the state itself. */
export const toneText: Record<Tone, string> = {
	busy: 'text-info',
	ok: 'text-ok',
	warn: 'text-warn',
	danger: 'text-danger',
	muted: 'text-fg-muted'
};
