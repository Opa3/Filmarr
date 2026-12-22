<script lang="ts">
	import type { Snippet } from 'svelte';

	/**
	 * A table in a frame of its own. On a narrow screen it scrolls sideways inside that frame
	 * and the page keeps its width. `head` holds the `<th>` cells of the one heading row,
	 * the content the `<tr>` rows; cells get their spacing here.
	 */
	let {
		head,
		children,
		label
	}: {
		head: Snippet;
		children: Snippet;
		/** What the table lists, for screen readers, if no heading next to it says so. */
		label?: string;
	} = $props();
</script>

<!-- `relative`: text for screen readers inside a cell stays inside the scrolling frame. -->
<div class="relative overflow-x-auto rounded-lg border border-border">
	<table
		aria-label={label}
		class="w-full text-left text-sm [&_td]:px-3 [&_td]:py-2 [&_th]:px-3 [&_th]:py-2 [&_th]:font-medium [&_th]:whitespace-nowrap"
	>
		<thead class="bg-surface-sunken text-fg-muted">
			<tr>{@render head()}</tr>
		</thead>
		<tbody class="divide-y divide-border">
			{@render children()}
		</tbody>
	</table>
</div>
