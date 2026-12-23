<script lang="ts">
	import { addressParams } from '#lib/address.ts';
	import { ApiError } from '#lib/api/client.ts';
	import {
		detectInterventions,
		getInterventionSummary,
		interventionKinds,
		listInterventions,
		type Intervention,
		type InterventionKind,
		type InterventionSummary
	} from '#lib/api/interventions.ts';
	import { access } from '#lib/auth/access.svelte.ts';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import BulkBar from '#lib/interventions/BulkBar.svelte';
	import {
		filterParams,
		noFilter,
		readFilter,
		selectable,
		type Filter
	} from '#lib/interventions/bulk.ts';
	import InterventionCard from '#lib/interventions/InterventionCard.svelte';
	import { interventionCount } from '#lib/interventions/count.svelte.ts';
	import { SCAN_POLL_MS, scanning } from '#lib/interventions/scan.ts';
	import {
		kindLabel,
		readShowing,
		replaceIn,
		showings,
		statesOf,
		type Showing
	} from '#lib/interventions/options.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { untrack } from 'svelte';
	import { CircleCheck, RefreshCw, SearchX } from '@lucide/svelte';

	/**
	 * What waits for a person (FP-14): one card per intervention, the longest waiting first.
	 * Put off ones and closed ones have their own view. A kind, or only unknown downloads (what
	 * Radarr and Sonarr cannot match to a title), narrows the list; ticked cards are decided
	 * together (`BulkBar`).
	 */
	const PAGE_SIZE = 50;
	/** How long "check now" waits before it asks again: the jobs start a few seconds later. */
	const AFTER_DETECT = 4_000;

	/** How many cards a click on "select all" fetches at once (the most the API gives). */
	const ALL_AT_ONCE = 200;

	let showing = $state<Showing>(readShowing(addressParams()));
	let filter = $state<Filter>(readFilter(addressParams()));
	/** The ticked cards, by id. */
	let selectedIds = $state<number[]>([]);
	let loadingAll = $state(false);
	let items = $state<Intervention[] | null>(null);
	let total = $state(0);
	let summary = $state<InterventionSummary | null>(null);
	let error = $state<ApiError | null>(null);
	let loadingMore = $state(false);
	let detecting = $state(false);
	let asked = 0;

	/** The view and the filter live in the address, so that a link can name them. */
	function navigate(view: Showing, scope: Filter): void {
		const search = new URLSearchParams({
			...(view === 'open' ? {} : { show: view }),
			...filterParams(scope)
		}).toString();
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/problems')}${search ? `?${search}` : ''}`, {
			replace: true,
			shallow: true
		});
	}

	function show(next: Showing): void {
		showing = next;
		navigate(next, filter);
	}

	function narrow(next: Filter): void {
		filter = next;
		navigate(showing, next);
	}

	const kindsOf = (scope: Filter): InterventionKind[] => (scope.kind ? [scope.kind] : []);

	async function load(current: Showing, scope: Filter, count = PAGE_SIZE): Promise<void> {
		const ticket = ++asked;
		try {
			const [found, counts] = await Promise.all([
				listInterventions({
					states: statesOf(current),
					kinds: kindsOf(scope),
					unmatched: scope.unmatched,
					limit: Math.min(200, count),
					lang: i18n.locale
				}),
				getInterventionSummary()
			]);
			if (ticket !== asked) return;
			items = found.items;
			total = found.total;
			summary = counts;
			error = null;
			// What left the list (decided elsewhere, by itself) cannot stay ticked.
			selectedIds = selectedIds.filter((id) =>
				found.items.some((item) => item.id === id && selectable(item))
			);
		} catch (cause) {
			if (ticket !== asked) return;
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	async function more(): Promise<void> {
		if (!items) return;
		loadingMore = true;
		const ticket = asked;
		try {
			const found = await listInterventions({
				states: statesOf(showing),
				kinds: kindsOf(filter),
				unmatched: filter.unmatched,
				limit: PAGE_SIZE,
				offset: items.length,
				lang: i18n.locale
			});
			if (ticket !== asked) return;
			const known = new Set(items.map((item) => item.id));
			items = [...items, ...found.items.filter((item) => !known.has(item.id))];
			total = found.total;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		} finally {
			loadingMore = false;
		}
	}

	function changed(next: Intervention): void {
		if (items) items = replaceIn(items, next, showing);
		void getInterventionSummary().then((counts) => (summary = counts));
	}

	// --- Several at once ------------------------------------------------------------------

	const ticked = $derived((items ?? []).filter((item) => selectedIds.includes(item.id)));
	const tickable = $derived((items ?? []).filter(selectable));
	const allTicked = $derived(tickable.length > 0 && ticked.length === tickable.length);
	const someTicked = $derived(ticked.length > 0 && !allTicked);

	function tick(id: number, on: boolean): void {
		selectedIds = on
			? [...selectedIds.filter((one) => one !== id), id]
			: selectedIds.filter((one) => one !== id);
	}

	/** Everything the filter holds, also what is not loaded yet. */
	async function tickEverything(): Promise<void> {
		if (!items) return;
		loadingAll = true;
		const ticket = asked;
		try {
			let all = items;
			while (all.length < total) {
				const found = await listInterventions({
					states: statesOf(showing),
					kinds: kindsOf(filter),
					unmatched: filter.unmatched,
					limit: ALL_AT_ONCE,
					offset: all.length,
					lang: i18n.locale
				});
				if (ticket !== asked) return;
				if (found.items.length === 0) break;
				all = [...all, ...found.items];
			}
			items = all;
			selectedIds = all.filter(selectable).map((item) => item.id);
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		} finally {
			loadingAll = false;
		}
	}

	/** A run of the bar is over: the list shows what is left, what was not decided stays ticked. */
	async function finished(result: { done: number[]; failed: number[] }): Promise<void> {
		selectedIds = result.failed;
		await load(showing, filter, items?.length ?? PAGE_SIZE);
	}

	/** A scan of Jellyfin is on its way: ask again until every card says how it ended. */
	const scanRuns = $derived(scanning(items ?? []));
	$effect(() => {
		if (!scanRuns) return;
		const timer = setInterval(
			() => void load(showing, filter, items?.length ?? PAGE_SIZE),
			SCAN_POLL_MS
		);
		return () => clearInterval(timer);
	});

	async function detect(): Promise<void> {
		detecting = true;
		try {
			await detectInterventions();
			await new Promise((done) => setTimeout(done, AFTER_DETECT));
			await load(showing, filter, items?.length ?? PAGE_SIZE);
			void interventionCount.refresh();
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		} finally {
			detecting = false;
		}
	}

	$effect(() => {
		const current = showing;
		const scope = filter;
		void i18n.locale;
		untrack(() => (selectedIds = []));
		void load(current, scope);
		// New, closed and decided interventions, here, by Hermes or by the services.
		return reloadOnLive(
			() =>
				void load(
					current,
					scope,
					untrack(() => items?.length ?? PAGE_SIZE)
				),
			{ events: ['problem.', 'action.'] }
		);
	});

	const filtered = $derived(filter.kind !== null || filter.unmatched);

	const showLabels: Record<Showing, string> = $derived({
		open: t('interventions.show.open'),
		snoozed: t('interventions.show.snoozed'),
		closed: t('interventions.show.closed')
	});
	const emptyText = $derived(
		filtered
			? t('interventions.empty.filtered')
			: showing === 'snoozed'
				? t('interventions.empty.snoozed')
				: showing === 'closed'
					? t('interventions.empty.closed')
					: t('interventions.empty.text')
	);
</script>

<PageHeader
	title={t('interventions.title')}
	note={summary
		? t('interventions.count', { open: summary.open, snoozed: summary.snoozed })
		: undefined}
>
	{#snippet actions()}
		{#if !access.readOnly}
			<button
				type="button"
				class={[button.secondary, 'inline-flex items-center gap-1.5']}
				disabled={detecting}
				title={t('interventions.detect.help')}
				onclick={detect}
			>
				<RefreshCw class={['size-3.5', detecting && 'animate-spin']} aria-hidden="true" />
				{detecting ? t('interventions.detecting') : t('interventions.detect')}
			</button>
		{/if}
	{/snippet}
</PageHeader>

<div class="grid max-w-5xl grid-cols-[minmax(0,1fr)] gap-5 uw:max-w-none">
	<div class="w-[26rem] max-w-full">
		<Segmented
			label={t('interventions.show')}
			value={showing}
			options={showings.map((value) => ({ value, label: showLabels[value] }))}
			onchange={show}
		/>
	</div>

	<div
		class="flex flex-wrap items-center gap-2"
		role="group"
		aria-label={t('interventions.filter.label')}
	>
		<button
			type="button"
			class={[button.secondary, filter.unmatched && 'bg-surface-hover font-semibold']}
			aria-pressed={filter.unmatched}
			title={t('interventions.filter.unmatched.help')}
			onclick={() => narrow({ ...filter, unmatched: !filter.unmatched })}
		>
			{t('interventions.filter.unmatched')}
			{#if summary && showing === 'open'}
				<span class="text-fg-muted tabular-nums">({summary.unmatched})</span>
			{/if}
		</button>
		<label class="sr-only" for="interventions-kind">{t('interventions.filter.kind')}</label>
		<select
			id="interventions-kind"
			class={[input, 'max-w-full']}
			value={filter.kind ?? ''}
			onchange={(event) => {
				const kind = event.currentTarget.value;
				narrow({
					...filter,
					kind: interventionKinds.find((one) => one === kind) ?? null
				});
			}}
		>
			<option value="">{t('interventions.filter.allKinds')}</option>
			{#each interventionKinds as kind (kind)}
				<option value={kind}>
					{t(kindLabel(kind))}{summary && showing === 'open'
						? ` (${summary.by_kind[kind] ?? 0})`
						: ''}
				</option>
			{/each}
		</select>
		{#if filtered}
			<button type="button" class={button.quiet} onclick={() => narrow(noFilter)}>
				{t('interventions.filter.reset')}
			</button>
		{/if}
	</div>

	{#if error && !items}
		<EmptyState icon={SearchX} text={t('interventions.error')}>
			<button type="button" class={button.secondary} onclick={() => load(showing, filter)}
				>{t('common.retry')}</button
			>
		</EmptyState>
	{:else if items === null}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{:else if items.length === 0}
		<EmptyState
			icon={CircleCheck}
			title={showing === 'open' ? t('interventions.empty.title') : undefined}
			text={emptyText}
		/>
	{:else}
		{#if !access.readOnly && tickable.length > 0}
			<div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
				<label class="inline-flex items-center gap-2 font-medium">
					<input
						type="checkbox"
						class="size-4"
						checked={allTicked}
						indeterminate={someTicked}
						onchange={(event) =>
							(selectedIds = event.currentTarget.checked ? tickable.map((item) => item.id) : [])}
					/>
					{t('interventions.select.all')}
				</label>
				{#if items.length < total}
					<button type="button" class={button.quiet} disabled={loadingAll} onclick={tickEverything}>
						{loadingAll
							? t('interventions.select.loading')
							: t('interventions.select.everything', { total })}
					</button>
				{/if}
			</div>
		{/if}

		{#if ticked.length > 0 && !access.readOnly}
			<BulkBar selected={ticked} onclear={() => (selectedIds = [])} onfinish={finished} />
		{/if}

		<ul
			class="grid grid-cols-[minmax(0,1fr)] gap-3 uw:grid-cols-2 uw:items-start"
			aria-label={t('interventions.title')}
		>
			{#each items as intervention (intervention.id)}
				<li id="intervention-{intervention.id}" class="flex min-w-0 scroll-mt-20 gap-3">
					{#if !access.readOnly && selectable(intervention)}
						<input
							type="checkbox"
							class="mt-5 size-4 shrink-0"
							checked={selectedIds.includes(intervention.id)}
							aria-label={t('interventions.select.one', {
								name: intervention.title?.name ?? intervention.reason
							})}
							onchange={(event) => tick(intervention.id, event.currentTarget.checked)}
						/>
					{:else if !access.readOnly}
						<span class="size-4 shrink-0" aria-hidden="true"></span>
					{/if}
					<div class="min-w-0 flex-1">
						<InterventionCard {intervention} onchange={changed} />
					</div>
				</li>
			{/each}
		</ul>

		{#if items.length < total}
			<div class="flex justify-center">
				<button type="button" class={button.secondary} disabled={loadingMore} onclick={more}>
					{loadingMore
						? t('common.loading')
						: t('interventions.more', { shown: items.length, total })}
				</button>
			</div>
		{/if}
	{/if}
</div>
