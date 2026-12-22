<script lang="ts">
	import type { HistoryEntry } from '#lib/api/titles.ts';
	import { toneDot } from '#lib/components/tone.ts';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import { describeHistory } from './history.ts';

	/**
	 * What happened, newest first: a dot in the colour of the step, the sentence, the details in
	 * the services' own words, and when. `withTitle`: each entry names its title and links to it
	 * (the history of all titles); on a title's own page that would repeat itself.
	 */
	let { entries, withTitle = false }: { entries: readonly HistoryEntry[]; withTitle?: boolean } =
		$props();
</script>

<ol class="grid grid-cols-[minmax(0,1fr)]">
	{#each entries as entry (entry.id)}
		{@const described = describeHistory(entry)}
		<li
			class="grid grid-cols-[0.75rem_minmax(0,1fr)] gap-x-3 border-b border-border py-2.5 text-sm last:border-b-0"
		>
			<span class={['mt-1.5 size-2 rounded-full', toneDot[described.tone]]} aria-hidden="true"
			></span>
			<span class="grid min-w-0 gap-0.5">
				<span class="flex min-w-0 flex-wrap items-baseline justify-between gap-x-3">
					<span class="min-w-0 [overflow-wrap:anywhere]">
						{#if withTitle && entry.title}
							<a
								href={resolve('/titles/[id]', { id: String(entry.title.id) })}
								class="font-semibold hover:underline">{entry.title.name}</a
							>
							<span class="text-fg-muted">·</span>
						{/if}
						{t(described.text.key, described.text.params)}
					</span>
					<time
						class="text-xs whitespace-nowrap text-fg-muted"
						datetime={entry.occurred_at}
						title={formatDateTime(entry.occurred_at, i18n.locale)}
						>{formatRelative(entry.occurred_at, i18n.locale)}</time
					>
				</span>
				{#if described.detail.length}
					<span class="text-xs [overflow-wrap:anywhere] text-fg-muted"
						>{described.detail.join(' · ')}</span
					>
				{/if}
			</span>
		</li>
	{/each}
</ol>
