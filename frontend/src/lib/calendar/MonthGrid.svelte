<script lang="ts">
	import type { CalendarEntry } from '#lib/api/calendar.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { dayTitle, weekdayNames, type Day } from './calendar.ts';
	import EntryChip from './EntryChip.svelte';

	/**
	 * The weeks of a month, Monday first, each day with what comes out. A day with more entries
	 * than fit shows how many more; that opens the list at this day.
	 */
	let {
		weeks,
		days,
		onmore
	}: {
		weeks: Day[][];
		days: Map<string, CalendarEntry[]>;
		onmore: (day: string) => void;
	} = $props();

	const LIMIT = 4;
	const names = $derived(weekdayNames(i18n.locale));
</script>

<div class="overflow-hidden rounded-lg border border-border">
	<div
		class="grid grid-cols-7 border-b border-border bg-surface-sunken text-xs font-semibold text-fg-muted"
		aria-hidden="true"
	>
		{#each names as name (name)}
			<span class="truncate px-2 py-1.5">{name}</span>
		{/each}
	</div>
	{#each weeks as week (week[0].key)}
		<div class="grid grid-cols-7 divide-x divide-border border-b border-border last:border-b-0">
			{#each week as day (day.key)}
				{@const entries = days.get(day.key) ?? []}
				{@const hidden = entries.length > LIMIT ? entries.length - (LIMIT - 1) : 0}
				<section
					class={[
						'grid min-h-28 min-w-0 content-start gap-0.5 p-1',
						!day.inMonth && 'bg-surface-sunken/60'
					]}
					aria-label={dayTitle(day.key, i18n.locale)}
				>
					<span
						class={[
							'mb-0.5 grid size-6 place-content-center rounded-full text-xs tabular-nums',
							day.today
								? 'bg-accent font-semibold text-accent-fg'
								: day.inMonth
									? 'text-fg'
									: 'text-fg-faint'
						]}
						aria-current={day.today ? 'date' : undefined}
					>
						{day.date.getDate()}
					</span>
					{#each hidden ? entries.slice(0, LIMIT - 1) : entries as entry (entry.key)}
						<EntryChip {entry} />
					{/each}
					{#if hidden}
						<button
							type="button"
							class="justify-self-start rounded-[5px] px-1.5 py-0.5 text-xs font-semibold text-fg-muted hover:bg-surface-sunken hover:text-fg"
							onclick={() => onmore(day.key)}
						>
							{t('calendar.more', { count: hidden })}
						</button>
					{/if}
				</section>
			{/each}
		</div>
	{/each}
</div>
