<script lang="ts">
	import type { CalendarEntry } from '#lib/api/calendar.ts';
	import { toneDot } from '#lib/components/tone.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import { entryBadge, episodesCode, releaseLabel } from './calendar.ts';

	/** An entry in a day of the month grid: a dot for its state, the name and what comes. */
	let { entry }: { entry: CalendarEntry } = $props();

	const badge = $derived(entryBadge(entry));
	const detail = $derived(
		entry.kind === 'series'
			? episodesCode(entry)
			: entry.release
				? t(releaseLabel[entry.release])
				: ''
	);
	const label = $derived([entry.name, detail, t(badge.label)].filter(Boolean).join(' · '));
	const chip =
		'flex min-w-0 items-center gap-1.5 rounded-[5px] px-1.5 py-0.5 text-xs leading-5 text-fg';
</script>

{#snippet content()}
	<span class={['size-1.5 shrink-0 rounded-full', toneDot[badge.tone]]} aria-hidden="true"></span>
	<span class="min-w-0 truncate">
		<span class="font-semibold">{entry.name}</span>
		<span class="text-fg-muted">{detail}</span>
	</span>
{/snippet}

{#if entry.title_id !== null}
	<a
		href={resolve('/titles/[id]', { id: String(entry.title_id) })}
		class={[chip, 'hover:bg-surface-sunken']}
		title={label}
		aria-label={label}
	>
		{@render content()}
	</a>
{:else}
	<span class={chip} title={label}>
		{@render content()}
	</span>
{/if}
