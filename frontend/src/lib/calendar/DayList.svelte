<script lang="ts">
	import type { CalendarEntry } from '#lib/api/calendar.ts';
	import RowList from '#lib/components/RowList.svelte';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { dayTitle } from './calendar.ts';
	import EntryRow from './EntryRow.svelte';

	/** The days that have entries, each with its heading and its entries as rows. */
	let {
		days,
		today
	}: {
		/** Day (`YYYY-MM-DD`) and its entries, in the order of the days. */
		days: [string, CalendarEntry[]][];
		today: string;
	} = $props();
</script>

<div class="grid grid-cols-[minmax(0,1fr)] gap-5">
	{#each days as [day, entries] (day)}
		<section
			id={`day-${day}`}
			class="grid scroll-mt-4 gap-2"
			aria-label={dayTitle(day, i18n.locale)}
		>
			<h2 class="flex items-baseline gap-2 text-sm font-semibold">
				{dayTitle(day, i18n.locale)}
				{#if day === today}
					<span class="text-xs font-semibold text-fg-muted">{t('calendar.today')}</span>
				{/if}
			</h2>
			<RowList framed>
				{#each entries as entry (entry.key)}
					<EntryRow {entry} />
				{/each}
			</RowList>
		</section>
	{/each}
</div>
