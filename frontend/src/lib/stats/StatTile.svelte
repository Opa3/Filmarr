<script lang="ts">
	// A number with its label and one quiet line under it. No chart: one value is a tile.
	let {
		label,
		value,
		hint
	}: {
		label: string;
		value: string;
		hint?: string;
	} = $props();
</script>

<div
	class="grid min-w-0 content-start gap-1 rounded-lg border border-border bg-surface-raised px-4 py-3"
>
	<span class="truncate text-xs font-semibold text-fg-muted">{label}</span>
	<span class="text-2xl font-semibold">{value}</span>
	{#if hint}
		<span class="text-xs text-fg-muted">{hint}</span>
	{/if}
</div>
