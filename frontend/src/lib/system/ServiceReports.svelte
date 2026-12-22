<script lang="ts">
	import { problemOf } from '#lib/api/problems.ts';
	import { checkServices, getServiceReports, type ServiceReports } from '#lib/api/system.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { formatBytes, formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import {
		healthLabel,
		healthTone,
		healthView,
		reportName,
		silentClients,
		spaceRows
	} from './services.ts';

	/**
	 * What the services report about themselves: the lines of their health checks and the free
	 * space of the root folders and the download clients. Filmarr asks every ten minutes (job
	 * `problems.services`, the same round that finds interventions); this shows the last round
	 * and asks no service itself. "Jetzt prüfen" starts a round at once.
	 */
	let {
		version = 0
	}: {
		/** Rises when the page looks again (twice a minute). */
		version?: number;
	} = $props();

	let reports = $state<ServiceReports | null>(null);
	let problem = $state<string | null>(null);
	/** A round was asked for here; the cards wait for its answer. */
	let asking = $state(false);

	const health = $derived(reports ? healthView(reports.services) : null);
	const rows = $derived(reports ? spaceRows(reports.services) : []);
	const silent = $derived(reports ? silentClients(reports.services) : []);
	const busy = $derived(asking || (reports?.checking ?? false));

	async function load(): Promise<ServiceReports | null> {
		try {
			reports = await getServiceReports();
			problem = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		}
		return reports;
	}

	$effect(() => {
		void version;
		void load();
	});

	/** Start a round and follow it until its answer is there (at most a minute). */
	async function checkNow(): Promise<void> {
		if (busy) return;
		const before = reports?.read_at ?? null;
		asking = true;
		try {
			await checkServices();
			for (let attempt = 0; attempt < 30; attempt++) {
				await new Promise((done) => setTimeout(done, 2_000));
				const now = await load();
				if (now && !now.checking && now.read_at !== before) break;
			}
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		} finally {
			asking = false;
		}
	}
</script>

{#snippet readAt()}
	{#if reports?.read_at}
		<span class="text-fg-muted">
			{t('system.services.readAt')}
			<time datetime={reports.read_at} title={formatDateTime(reports.read_at, i18n.locale)}
				>{formatRelative(reports.read_at, i18n.locale)}</time
			>
		</span>
	{/if}
	<button type="button" disabled={busy} onclick={checkNow} class={button.secondary}>
		{busy ? t('system.services.checking') : t('system.services.check')}
	</button>
{/snippet}

<Card id="health" title={t('system.health')} text={t('system.health.help')}>
	{#snippet actions()}
		{@render readAt()}
	{/snippet}

	{#if problem}
		<p class="text-sm text-danger" role="alert">{problem}</p>
	{/if}
	{#if reports === null}
		{#if !problem}<p class="text-sm text-fg-muted">{t('common.loading')}</p>{/if}
	{:else if reports.read_at === null}
		<p class="text-sm text-fg-muted">{t('system.services.notYet')}</p>
	{:else if health && health.speaking.length === 0 && health.quiet.length === 0}
		<p class="text-sm text-fg-muted">
			{t('system.health.none')}
			<a href={resolve('/settings/connections')} class="link">{t('system.services.connect')}</a>
		</p>
	{:else if health}
		{#each health.speaking as report (report.kind)}
			<section class="grid gap-2" aria-label={reportName(report)}>
				<div class="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
					<h3 class="font-medium">{reportName(report)}</h3>
					{#if report.link}
						<a href={report.link} class="text-sm link" target="_blank" rel="external noreferrer"
							>{t('system.services.open', { service: reportName(report) })}</a
						>
					{/if}
				</div>
				{#if report.error !== null}
					<p class="text-sm [overflow-wrap:anywhere] text-danger">
						{t('system.services.notAsked', { reason: report.error })}
					</p>
				{:else}
					<ul class="grid grid-cols-[minmax(0,1fr)] gap-2">
						{#each report.health as line, index (index)}
							<li
								class="grid grid-cols-[minmax(0,1fr)] gap-x-3 gap-y-1 text-sm sm:grid-cols-[7rem_minmax(0,1fr)] sm:items-baseline"
							>
								<span
									><StatusBadge
										label={t(healthLabel[line.level])}
										tone={healthTone[line.level]}
									/></span
								>
								<span class="[overflow-wrap:anywhere]">
									{line.message}
									{#if line.wiki_url}
										<a
											href={line.wiki_url}
											class="whitespace-nowrap link"
											target="_blank"
											rel="external noreferrer">{t('system.health.more')}</a
										>
									{/if}
								</span>
							</li>
						{/each}
					</ul>
				{/if}
			</section>
		{/each}
		{#if health.quiet.length > 0}
			<p
				class={[
					'text-sm text-fg-muted',
					health.speaking.length > 0 && 'border-t border-border pt-3'
				]}
			>
				{t('system.health.quiet', { services: health.quiet.map(reportName).join(', ') })}
			</p>
		{/if}
	{/if}
</Card>

<Card id="space" title={t('system.space')} text={t('system.space.help')}>
	{#if reports === null}
		{#if !problem}<p class="text-sm text-fg-muted">{t('common.loading')}</p>{/if}
	{:else if reports.read_at === null}
		<p class="text-sm text-fg-muted">{t('system.services.notYet')}</p>
	{:else if rows.length === 0 && silent.length === 0}
		<p class="text-sm text-fg-muted">{t('system.space.none')}</p>
	{:else}
		<ul class="grid grid-cols-[minmax(0,1fr)] gap-4">
			{#each rows as row (row.key)}
				{@const free = row.space.free_bytes}
				{@const total = row.space.total_bytes}
				<li class="grid gap-1.5 text-sm">
					<div class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
						<span class="font-medium">{reportName(row.report)}</span>
						<span class="font-mono text-xs [overflow-wrap:anywhere] text-fg-muted">
							{row.space.path ?? t('system.space.clientFolder')}
						</span>
						<span class="ml-auto text-fg-muted tabular-nums">
							{#if !row.space.accessible}
								<span class="text-danger">{t('system.space.inaccessible')}</span>
							{:else if free !== null && total !== null}
								{t('system.space.freeOf', {
									free: formatBytes(free, i18n.locale),
									total: formatBytes(total, i18n.locale)
								})}
							{:else if free !== null}
								{t('system.space.free', { free: formatBytes(free, i18n.locale) })}
							{:else}
								{t('system.space.unknown')}
							{/if}
						</span>
					</div>
					{#if row.used !== null}
						<div
							class="h-2 overflow-hidden rounded-full bg-surface-sunken"
							role="meter"
							aria-label={t('system.space.meter', {
								service: reportName(row.report),
								path: row.space.path ?? t('system.space.clientFolder')
							})}
							aria-valuemin={0}
							aria-valuemax={100}
							aria-valuenow={Math.round(row.used * 100)}
						>
							<div
								class={['h-full rounded-full', row.space.low ? 'bg-warn' : 'bg-fg-muted']}
								style:width="{row.used * 100}%"
							></div>
						</div>
					{/if}
					{#if row.space.low}
						<p class="text-xs text-warn">
							{t('system.space.low', { limit: reports.low_space_gb })}
						</p>
					{/if}
				</li>
			{/each}
			{#each silent as report (report.kind)}
				<li class="text-sm [overflow-wrap:anywhere]">
					<span class="font-medium">{reportName(report)}</span>
					<span class="text-danger"
						>{t('system.services.notAsked', { reason: report.error ?? '' })}</span
					>
				</li>
			{/each}
		</ul>
	{/if}
</Card>
