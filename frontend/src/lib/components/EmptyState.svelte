<script lang="ts">
	import type { Component, Snippet } from 'svelte';

	/**
	 * What a page or a list shows while it has nothing to show: a quiet icon, what is missing,
	 * and below it the way to change that (a link or a button), if there is one.
	 */
	let {
		icon: Icon,
		title,
		text,
		children
	}: {
		icon: Component<{ class?: string }>;
		/** The state in a few words. */
		title?: string;
		/** What to do about it, or why it is so. */
		text: string;
		/** The way out: a link or a button. */
		children?: Snippet;
	} = $props();
</script>

<div
	class="grid justify-items-center gap-2 rounded-lg border border-dashed border-border bg-surface-raised px-6 py-16 text-center text-fg-muted"
>
	<Icon class="size-10" />
	{#if title}<p class="mt-1 text-lg font-semibold text-fg">{title}</p>{/if}
	<p class={['max-w-md', title ? '' : 'text-fg']}>{text}</p>
	{#if children}
		<div class="mt-3 flex flex-wrap justify-center gap-2">{@render children()}</div>
	{/if}
</div>
