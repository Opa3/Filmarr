<script lang="ts">
	import { listInterventions, type Intervention } from '#lib/api/interventions.ts';
	import { posterUrl } from '#lib/api/titles.ts';
	import Card from '#lib/components/Card.svelte';
	import Poster from '#lib/components/Poster.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import { resolve } from '$app/paths';
	import { kindLabel, kindTone, serviceOf } from './options.ts';

	/**
	 * The start page's hint at what waits for a person: the open interventions that wait
	 * longest, each a link to its card. Nothing is shown while none is open.
	 */
	const SHORT = 3;

	let items = $state<Intervention[]>([]);
	let total = $state(0);

	async function load(): Promise<void> {
		try {
			const found = await listInterventions({
				states: ['open'],
				limit: SHORT,
				lang: i18n.locale
			});
			items = found.items;
			total = found.total;
		} catch {
			// The start page works without it.
		}
	}

	$effect(() => {
		void i18n.locale;
		void load();
		return reloadOnLive(() => void load(), { events: ['problem.', 'action.'] });
	});
</script>

{#if total > 0}
	<Card title={t('interventions.block.title')} flush>
		{#snippet actions()}
			<a href={resolve('/problems')} class="link"
				>{t('interventions.block.all', { count: total })}</a
			>
		{/snippet}
		<RowList label={t('interventions.block.title')}>
			{#each items as intervention (intervention.id)}
				{@const title = intervention.title}
				<li>
					<a
						href="{resolve('/problems')}#intervention-{intervention.id}"
						class="flex min-w-0 items-start gap-3 px-4 py-3 hover:bg-surface-hover"
					>
						{#if title}
							<span class="w-10 shrink-0">
								<Poster src={posterUrl(title, 'small')} title={title.name} kind={title.kind} />
							</span>
						{/if}
						<span class="grid min-w-0 gap-1">
							<span class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
								<span class="font-semibold [overflow-wrap:anywhere]"
									>{title?.name ?? serviceOf(intervention) ?? t(kindLabel(intervention.kind))}</span
								>
								<StatusBadge
									label={t(kindLabel(intervention.kind))}
									tone={kindTone[intervention.kind]}
								/>
							</span>
							<span class="line-clamp-2 text-fg-muted">{intervention.reason}</span>
						</span>
					</a>
				</li>
			{/each}
		</RowList>
		{#if total > items.length}
			<p class="border-t border-border px-4 py-2.5 text-xs text-fg-muted">
				{t('interventions.block.more', { count: total - items.length })}
			</p>
		{/if}
	</Card>
{/if}
