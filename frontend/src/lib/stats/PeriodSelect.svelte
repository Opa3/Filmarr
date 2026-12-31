<script lang="ts">
	import type { StatsPeriod } from '#lib/api/stats.ts';
	import Segmented from '#lib/components/Segmented.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';

	// 30 days, 12 weeks or 12 months, with a word on what it applies to.
	let {
		period,
		onchange,
		note
	}: { period: StatsPeriod; onchange: (period: StatsPeriod) => void; note: string } = $props();
</script>

<div class="flex flex-wrap items-end gap-x-4 gap-y-2">
	<div class="w-80 max-w-full">
		<Segmented
			label={t('stats.period')}
			value={period}
			options={[
				{ value: 'days', label: t('stats.period.days') },
				{ value: 'weeks', label: t('stats.period.weeks') },
				{ value: 'months', label: t('stats.period.months') }
			]}
			{onchange}
		/>
	</div>
	<p class="pb-2.5 text-xs text-fg-muted">{note}</p>
</div>
