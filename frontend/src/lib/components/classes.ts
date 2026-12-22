/**
 * The classes of buttons and inputs, in one place, so that they look alike on every page.
 * `primary` is the one main action of a form, `secondary` everything next to it, `quiet` a way
 * back or out, `danger` the second click of something that cannot be undone. The `small` ones
 * are for actions inside a row of a list.
 */
const shape = 'rounded-md font-medium disabled:opacity-50';
const normal = 'px-3 py-1.5 text-sm';
const small = 'px-2 py-1 text-xs whitespace-nowrap';

export const button = {
	primary: `${shape} ${normal} bg-accent text-accent-fg`,
	secondary: `${shape} ${normal} border border-border hover:bg-surface-sunken`,
	quiet: `${shape} ${normal} text-fg-muted hover:bg-surface-sunken hover:text-fg`,
	danger: `${shape} ${normal} bg-danger text-accent-fg`,
	smallSecondary: `${shape} ${small} border border-border hover:bg-surface-sunken`,
	smallQuiet: `${shape} ${small} text-fg-muted hover:bg-surface-sunken hover:text-fg`,
	smallDanger: `${shape} ${small} bg-danger text-accent-fg`,
	/** Opens the second click of a deletion: reads as a warning, does nothing yet. */
	smallWarn: `${shape} ${small} text-danger hover:bg-surface-sunken`
} as const;

/** An input, a select or a textarea. Add `border-danger` for a field with an error. */
export const input = 'rounded-md border border-border bg-surface px-3 py-1.5 text-sm text-fg';
