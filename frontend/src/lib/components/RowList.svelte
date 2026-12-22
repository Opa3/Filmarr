<script lang="ts">
	import type { Snippet } from 'svelte';

	/**
	 * A list of rows with a line between them. The content holds the `<li>` rows. A row that
	 * lays its parts out with `flex flex-wrap` breaks into lines on a narrow screen instead of
	 * running out of the frame. `framed`: with its own border, for a list that stands alone;
	 * inside a card the card is the frame.
	 */
	let {
		children,
		framed = false,
		label
	}: { children: Snippet; framed?: boolean; label?: string } = $props();
</script>

<ul
	aria-label={label}
	class={[
		'uw-rows min-w-0 divide-y divide-border text-sm [&>li]:min-w-0',
		framed && 'rounded-lg border border-border'
	]}
>
	{@render children()}
</ul>
