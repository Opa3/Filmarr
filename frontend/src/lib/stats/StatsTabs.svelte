<script lang="ts">
	import type { StatsPeriod } from '#lib/api/stats.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import type { MessageKey } from '#lib/i18n/translate.ts';
	import { resolve } from '$app/paths';
	import { statsSearch, statsTabs, type StatsTab } from './tabs.ts';

	// The three tabs at the top of the page; each has its own address.
	let { tab, period }: { tab: StatsTab; period: StatsPeriod } = $props();

	const labels: Record<StatsTab, MessageKey> = {
		overview: 'stats.tabs.overview',
		people: 'stats.tabs.people',
		tech: 'stats.tabs.tech'
	};
</script>

<nav aria-label={t('stats.tabs.label')} class="flex gap-1 overflow-x-auto border-b border-border">
	{#each statsTabs as entry (entry)}
		<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved, plus a query -->
		<a
			href={`${resolve('/stats')}${statsSearch(entry, period)}`}
			aria-current={entry === tab ? 'page' : undefined}
			class={[
				'-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap',
				entry === tab
					? 'border-accent text-fg'
					: 'border-transparent text-fg-muted hover:border-border hover:text-fg'
			]}>{t(labels[entry])}</a
		>
		<!-- eslint-enable svelte/no-navigation-without-resolve -->
	{/each}
</nav>
