<script lang="ts">
	import { formatPercent } from '#lib/format.ts';
	import { i18n } from '#lib/i18n/index.svelte.ts';
	import type { Tone } from '#lib/components/tone.ts';
	import { toneDot } from '#lib/components/tone.ts';

	/**
	 * How far a download has come: a thin flat bar in the colour of its state, and the share as
	 * a number next to it unless `bare`.
	 */
	let {
		value,
		tone = 'busy',
		bare = false,
		label
	}: {
		/** 0 to 1. */
		value: number;
		tone?: Tone;
		bare?: boolean;
		/** What loads, for screen readers. */
		label?: string;
	} = $props();

	const share = $derived(Math.min(1, Math.max(0, value)));
</script>

<div class="flex min-w-0 items-center gap-2">
	<div
		class="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-surface-sunken"
		role="progressbar"
		aria-label={label}
		aria-valuemin={0}
		aria-valuemax={100}
		aria-valuenow={Math.round(share * 100)}
	>
		<div class={['h-full rounded-full', toneDot[tone]]} style:width="{share * 100}%"></div>
	</div>
	{#if !bare}
		<span class="w-10 shrink-0 text-right text-xs text-fg-muted tabular-nums"
			>{formatPercent(share, i18n.locale)}</span
		>
	{/if}
</div>
