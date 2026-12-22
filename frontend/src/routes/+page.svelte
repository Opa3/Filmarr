<script lang="ts">
	import { hasSeen, whenSettled } from '#lib/account/account.svelte.ts';
	import QueueLine from '#lib/activity/QueueLine.svelte';
	import { access } from '#lib/auth/access.svelte.ts';
	import { listQueue, type QueueEntry } from '#lib/api/activity.ts';
	import { getOverview, type Overview } from '#lib/api/overview.ts';
	import { listRequests, type RequestEntry } from '#lib/api/requests.ts';
	import { listTitles, posterUrl, type HistoryEntry, type Title } from '#lib/api/titles.ts';
	import Card from '#lib/components/Card.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Poster from '#lib/components/Poster.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import { button } from '#lib/components/classes.ts';
	import { toneText } from '#lib/components/tone.ts';
	import { LiveConnections } from '#lib/connections/live.svelte.ts';
	import ServiceStates from '#lib/connections/ServiceStates.svelte';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import OverviewBlock from '#lib/interventions/OverviewBlock.svelte';
	import { queueSources, reloadOnLive, titleEvents } from '#lib/live/live.ts';
	import {
		countThere,
		failingSources,
		latestArrivals,
		sumProblems
	} from '#lib/overview/numbers.ts';
	import NowBlock from '#lib/playback/NowBlock.svelte';
	import RequestRow from '#lib/requests/RequestRow.svelte';
	import TitleRow from '#lib/titles/TitleRow.svelte';
	import { tour } from '#lib/tour/tour.svelte.ts';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { SearchX, Unplug } from '@lucide/svelte';

	/**
	 * At a glance: the state of the services (FP-04), then what waits on a person, what loads,
	 * what is stuck and what arrived last. Each part leads to its page.
	 */
	const SHORT = 5;
	type NumberTarget =
		'/requests?only=waiting' | '/activity' | '/titles?show=problem' | '/titles?show=there';

	// A reader (docs/personen.md#leser) sees no connections, nothing played and no setup: the
	// overview shows them what is going on with the titles only.
	const connections = new LiveConnections();
	$effect(() => {
		if (access.readOnly) return;
		return connections.follow();
	});

	let overview = $state<Overview | null>(null);
	let queue = $state<QueueEntry[]>([]);
	let waiting = $state<RequestEntry[]>([]);
	let stuck = $state<Title[]>([]);
	let failed = $state(false);

	async function load(): Promise<void> {
		try {
			const [found, loading, requests, problems] = await Promise.all([
				getOverview(),
				listQueue(),
				listRequests({ only: 'waiting', limit: SHORT }),
				listTitles({ problem: true, sort: 'changed', descending: true, limit: SHORT })
			]);
			overview = found;
			queue = loading;
			waiting = requests.items;
			stuck = problems.items;
			failed = false;
		} catch {
			failed = true;
		}
	}

	const connected = $derived(
		access.readOnly || (!!connections.list && connections.list.length > 0)
	);

	// Nothing connected yet: the setup assistant takes over, unless the person put it aside
	// (docs/einfuehrung.md). Only here, where the login leads, not on a page someone was sent to.
	const user = $derived(page.data.auth?.user ?? null);
	let offered = false;
	$effect(() => {
		if (offered || !user || access.readOnly) return;
		if (connections.list === null || connections.list.length > 0) return;
		offered = true;
		const who = user;
		void whenSettled(who).then(() => {
			if (!hasSeen('setup', who)) void goto(resolve('/setup'), { replace: true });
		});
	});

	// With services set up, the tour through the pages offers itself once (docs/einfuehrung.md).
	$effect(() => {
		if (connected && user && !access.readOnly) tour.offer(user);
	});

	$effect(() => {
		if (!connected) return;
		void load();
		// New events of titles and decisions, and every run of the queues (progress).
		return reloadOnLive(() => void load(), {
			events: [...titleEvents, 'action.request_'],
			sources: queueSources
		});
	});

	const problems = $derived(overview ? sumProblems(overview) : 0);
	const there = $derived(overview ? countThere(overview) : 0);
	const arrivals = $derived<HistoryEntry[]>(overview ? latestArrivals(overview.recent, 6) : []);
	const failing = $derived(overview ? failingSources(overview.sources) : []);
</script>

<PageHeader title={t('overview.title')} />

<div class="grid max-w-6xl grid-cols-[minmax(0,1fr)] gap-6 uw:max-w-none">
	{#if connected}
		{#if connections.list && !access.readOnly}
			<ServiceStates connections={connections.list} />
		{/if}
		<OverviewBlock />
		{#if !access.readOnly}
			<NowBlock />
		{/if}

		{#if overview}
			<ul
				class="grid grid-cols-2 gap-3 lg:grid-cols-4"
				aria-label={t('overview.numbers')}
				data-tour="overview-numbers"
			>
				{@render number(
					t('overview.number.waiting'),
					overview.requests_pending,
					overview.requests_pending > 0 ? toneText.warn : '',
					'/requests?only=waiting'
				)}
				{@render number(
					t('overview.number.loading'),
					overview.downloads,
					overview.downloads > 0 ? toneText.busy : '',
					'/activity'
				)}
				{@render number(
					t('overview.number.stuck'),
					problems,
					problems > 0 ? toneText.danger : '',
					'/titles?show=problem'
				)}
				{@render number(t('overview.number.there'), there, '', '/titles?show=there')}
			</ul>

			{#if failing.length > 0}
				<div class="grid gap-1 rounded-lg border border-border bg-surface-raised px-4 py-3 text-sm">
					<p class="font-semibold text-warn">{t('overview.sync.title')}</p>
					<ul class="grid gap-1 text-fg-muted">
						{#each failing as source (source.source)}
							<li class="[overflow-wrap:anywhere]">
								{t('overview.sync.failing', { source: source.source, count: source.failures })}
								{#if source.last_error}<span class="text-xs">· {source.last_error}</span>{/if}
							</li>
						{/each}
					</ul>
				</div>
			{/if}

			<div class="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-2 uw:grid-cols-4">
				<Card title={t('overview.loading.title')} flush>
					{#snippet actions()}
						<a href={resolve('/activity')} class="link">{t('overview.loading.all')}</a>
					{/snippet}
					{#if queue.length === 0}
						<p class="px-4 py-4 text-sm text-fg-muted">{t('overview.loading.none')}</p>
					{:else}
						<RowList label={t('overview.loading.title')}>
							{#each queue.slice(0, SHORT) as item (item.key)}
								<QueueLine {item} />
							{/each}
						</RowList>
						{#if queue.length > SHORT}
							<p class="border-t border-border px-4 py-2.5 text-xs text-fg-muted">
								{t('overview.loading.more', { count: queue.length - SHORT })}
							</p>
						{/if}
					{/if}
				</Card>

				<Card title={t('overview.waiting.title')} flush>
					{#snippet actions()}
						<a href={resolve('/requests')} class="link">{t('overview.waiting.all')}</a>
					{/snippet}
					{#if waiting.length === 0}
						<p class="px-4 py-4 text-sm text-fg-muted">{t('overview.waiting.none')}</p>
					{:else}
						<RowList label={t('overview.waiting.title')}>
							{#each waiting as request (request.id)}
								<RequestRow {request} ondecided={() => load()} />
							{/each}
						</RowList>
					{/if}
				</Card>

				<Card title={t('overview.stuck.title')} flush>
					{#snippet actions()}
						<a href={resolve('/titles?show=problem')} class="link">{t('overview.stuck.all')}</a>
					{/snippet}
					{#if stuck.length === 0}
						<p class="px-4 py-4 text-sm text-fg-muted">{t('overview.stuck.none')}</p>
					{:else}
						<RowList label={t('overview.stuck.title')}>
							{#each stuck as title (title.id)}
								<TitleRow {title} />
							{/each}
						</RowList>
					{/if}
				</Card>

				<Card title={t('overview.arrived.title')}>
					{#snippet actions()}
						<a href={resolve('/activity?show=arrivals')} class="link">{t('overview.arrived.all')}</a
						>
					{/snippet}
					{#if arrivals.length === 0}
						<p class="text-sm text-fg-muted">{t('overview.arrived.none')}</p>
					{:else}
						<ul
							class="grid grid-cols-3 gap-x-3 gap-y-4 sm:grid-cols-6 lg:grid-cols-3 xl:grid-cols-6"
						>
							{#each arrivals as entry (entry.id)}
								{#if entry.title}
									<li class="min-w-0">
										<a
											href={resolve('/titles/[id]', { id: String(entry.title.id) })}
											class="group grid min-w-0 gap-1.5"
										>
											<Poster
												src={posterUrl(entry.title, 'small')}
												title={entry.title.name}
												kind={entry.title.kind}
											/>
											<span class="truncate text-xs font-semibold group-hover:underline"
												>{entry.title.name}</span
											>
											<time
												class="text-xs text-fg-muted"
												datetime={entry.occurred_at}
												title={formatDateTime(entry.occurred_at, i18n.locale)}
												>{formatRelative(entry.occurred_at, i18n.locale)}</time
											>
										</a>
									</li>
								{/if}
							{/each}
						</ul>
					{/if}
				</Card>
			</div>
		{:else if failed}
			<EmptyState icon={SearchX} text={t('overview.error')}>
				<button type="button" class={button.secondary} onclick={load}>{t('common.retry')}</button>
			</EmptyState>
		{/if}
	{:else if connections.list || connections.failed}
		<EmptyState icon={Unplug} title={t('overview.empty.title')} text={t('overview.empty.text')}>
			<a href={resolve('/setup')} class={button.primary}>{t('setup.open')}</a>
			<a href={resolve('/settings/connections')} class={button.secondary}
				>{t('overview.empty.action')}</a
			>
		</EmptyState>
	{/if}
</div>

{#snippet number(label: string, value: number, tone: string, target: NumberTarget)}
	<li class="min-w-0">
		<a
			href={resolve(target)}
			class="grid min-w-0 gap-1 rounded-lg border border-border bg-surface-raised px-4 py-3 hover:bg-surface-hover"
		>
			<span class="truncate text-xs font-semibold text-fg-muted">{label}</span>
			<span class={['text-2xl font-semibold tabular-nums', tone]}>{value}</span>
		</a>
	</li>
{/snippet}
