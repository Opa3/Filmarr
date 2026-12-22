<script lang="ts">
	import {
		failureOf,
		searchReleases,
		type ReleaseHit,
		type ReleaseList
	} from '#lib/api/interventions.ts';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { formatBytes } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import { failureText } from './options.ts';
	import { ageText, hitMeta, sortHits } from './releases.ts';

	/**
	 * The hits of the interactive search for an intervention, rejected ones too, with the reason
	 * the service gave. Before anyone chooses, it says which download of the title is removed
	 * and blocked first (`replaces`). `replacing`: the option replaces what loads now.
	 */
	let {
		interventionId,
		replacing,
		busy = false,
		onpick
	}: {
		interventionId: number;
		replacing: boolean;
		busy?: boolean;
		onpick: (hit: ReleaseHit) => void;
	} = $props();

	const SHORT = 8;

	let found = $state<ReleaseList | null>(null);
	let problem = $state<Text | null>(null);
	let season = $state<number | undefined>(undefined);
	let all = $state(false);
	/** Only the newest answer counts when the season changes quickly. */
	let asked = 0;
	const seasonId = $props.id();

	async function search(chosen: number | undefined): Promise<void> {
		const ticket = ++asked;
		found = null;
		problem = null;
		try {
			const list = await searchReleases(interventionId, chosen);
			if (ticket !== asked) return;
			found = list;
			season = list.season ?? undefined;
		} catch (error) {
			if (ticket !== asked) return;
			problem = failureText(failureOf(error));
		}
	}

	$effect(() => {
		void search(undefined);
	});

	const hits = $derived(found ? sortHits(found.releases) : []);
	const shown = $derived(all ? hits : hits.slice(0, SHORT));
</script>

<div class="grid min-w-0 gap-3">
	<h3 class="text-sm font-semibold">{t('interventions.releases.title')}</h3>

	{#if found && found.seasons.length > 1}
		<label class="grid max-w-48 gap-1 text-xs font-semibold text-fg-muted" for={seasonId}>
			{t('interventions.releases.season')}
			<select
				id={seasonId}
				class={input}
				value={season}
				onchange={(event) => void search(Number(event.currentTarget.value))}
			>
				{#each found.seasons as number (number)}
					<option value={number}>{t('interventions.releases.seasonNumber', { number })}</option>
				{/each}
			</select>
		</label>
	{/if}

	{#if problem}
		<p class="text-sm text-danger" role="alert">{t(problem.key, problem.params)}</p>
		<span>
			<button type="button" class={button.smallSecondary} onclick={() => search(season)}
				>{t('interventions.releases.searchAgain')}</button
			>
		</span>
	{:else if !found}
		<p class="text-sm text-fg-muted" role="status">{t('interventions.releases.searching')}</p>
	{:else}
		{#if found.replaces.length > 0}
			<p class="text-sm [overflow-wrap:anywhere] text-warn">
				{t('interventions.releases.replaces', { releases: found.replaces.join(', ') })}
			</p>
		{:else if replacing}
			<p class="text-sm text-fg-muted">{t('interventions.releases.replacesNothing')}</p>
		{/if}

		{#if hits.length === 0}
			<p class="text-sm text-fg-muted">{t('interventions.releases.none')}</p>
		{:else}
			<ul class="grid divide-y divide-border rounded-md border border-border bg-surface">
				{#each shown as hit (hit.id)}
					{@const age = ageText(hit)}
					<li class="flex min-w-0 flex-wrap items-start gap-x-3 gap-y-2 px-3 py-2.5">
						<div class="grid min-w-0 flex-[1_1_16rem] gap-1">
							<span class="text-sm font-medium [overflow-wrap:anywhere]">{hit.title}</span>
							<span class="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-fg-muted">
								{#if !hit.download_allowed}
									<StatusBadge label={t('interventions.releases.blocked')} tone="danger" />
								{:else if hit.approved}
									<StatusBadge label={t('interventions.releases.approved')} tone="ok" />
								{:else}
									<StatusBadge label={t('interventions.releases.rejected')} tone="warn" />
								{/if}
								{#each hitMeta(hit) as part (part)}<span>{part}</span>{/each}
								<span>{formatBytes(hit.size_bytes, i18n.locale)}</span>
								{#if hit.seeders !== null}
									<span>{t('interventions.releases.peers', { seeders: hit.seeders })}</span>
								{/if}
								{#if age}<span>{t(age.key, age.params)}</span>{/if}
							</span>
							{#if hit.rejections.length > 0}
								<ul class="grid gap-0.5 text-xs [overflow-wrap:anywhere] text-fg-muted">
									{#each hit.rejections as rejection, index (index)}<li>{rejection}</li>{/each}
								</ul>
							{/if}
						</div>
						<button
							type="button"
							class={[button.smallSecondary, 'ml-auto']}
							disabled={busy || !hit.download_allowed}
							aria-label={t('interventions.releases.grabTitle', { release: hit.title })}
							onclick={() => onpick(hit)}>{t('interventions.releases.grab')}</button
						>
					</li>
				{/each}
			</ul>
			{#if hits.length > SHORT}
				<span>
					<button type="button" class={button.smallQuiet} onclick={() => (all = !all)}>
						{all
							? t('interventions.releases.fewer')
							: t('interventions.releases.all', { count: hits.length })}
					</button>
				</span>
			{/if}
		{/if}
	{/if}
</div>
