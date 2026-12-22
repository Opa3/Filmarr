<script lang="ts">
	import { fraction, type BarRow } from './figures.ts';

	// Ranked rows with a thin bar from one baseline, longest = largest value. One hue: the rows
	// are parts of one measure, the label says which is which.
	let { rows, empty }: { rows: BarRow[]; empty: string } = $props();

	const max = $derived(Math.max(0, ...rows.map((row) => row.value)));
</script>

{#if rows.length === 0}
	<p class="text-sm text-fg-muted">{empty}</p>
{:else}
	<ol class="grid gap-3">
		{#each rows as row (row.key)}
			<li class="grid gap-1">
				<div class="flex items-baseline justify-between gap-3 text-sm">
					{#if row.href}
						<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved by the page -->
						<a href={row.href} class="min-w-0 truncate hover:underline" title={row.label}
							>{row.label}</a
						>
					{:else}
						<span class="min-w-0 truncate" title={row.label}>{row.label}</span>
					{/if}
					<span class="shrink-0 font-medium tabular-nums">{row.display}</span>
				</div>
				<div class="h-2">
					{#if row.value > 0}
						<div
							class="h-2 min-w-1 rounded-r-[4px] bg-accent"
							style:width={`${fraction(row.value, max) * 100}%`}
						></div>
					{/if}
				</div>
				{#if row.detail}
					<span class="text-xs text-fg-muted">{row.detail}</span>
				{/if}
			</li>
		{/each}
	</ol>
{/if}
