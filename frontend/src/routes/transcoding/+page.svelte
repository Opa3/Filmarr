<script lang="ts">
	import { addressParams } from '#lib/address.ts';
	import { ApiError } from '#lib/api/client.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import type { StatsPeriod } from '#lib/api/stats.ts';
	import {
		getTranscoding,
		listTranscodeItems,
		scanTranscoding,
		transcodingCode,
		type TranscodeGroup,
		type TranscodeItem,
		type TranscodingOverview
	} from '#lib/api/transcoding.ts';
	import Card from '#lib/components/Card.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button } from '#lib/components/classes.ts';
	import { formatBytes, formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import { readPeriod } from '#lib/stats/figures.ts';
	import ItemRow from '#lib/transcoding/ItemRow.svelte';
	import Savings from '#lib/transcoding/Savings.svelte';
	import { readView, savingsSearch, type View } from '#lib/transcoding/savings.ts';
	import { intro, nothingOpen, openCount, stateLine } from '#lib/transcoding/words.ts';
	import { afterNavigate, goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { Shrink, TriangleAlert } from '@lucide/svelte';

	/**
	 * "Verkleinern" (docs/verkleinern.md): what Tdarr converts right now and why nothing does,
	 * how much room was gained, and the files that are still open, done or left as they are.
	 * "Statistik" tells what was gained over time (`?view=stats`).
	 */
	const PAGE_SIZE = 50;
	/** While something runs its progress is worth asking for often; else once a minute. */
	const BUSY_EVERY = 10_000;
	const IDLE_EVERY = 60_000;

	let overview = $state<TranscodingOverview | null>(null);
	let group = $state<TranscodeGroup>('open');
	let items = $state<TranscodeItem[] | null>(null);
	let total = $state(0);
	let error = $state<ApiError | null>(null);
	let loadingMore = $state(false);
	let scanning = $state(false);
	let notice = $state<string | null>(null);
	/** Only the newest answer counts when the group changes quickly. */
	let asked = 0;
	let view = $state<View>(readView(addressParams()));
	let period = $state<StatsPeriod>(readPeriod(addressParams()));

	function show(next: View, chosen: StatsPeriod): void {
		view = next;
		period = chosen;
		const search = savingsSearch(next, chosen);
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/transcoding')}${search}`, { replace: true, shallow: true });
	}

	// The entry in the sidebar changes only the address: the page stays, so the view follows it.
	afterNavigate((navigation) => {
		if (navigation.type === 'enter' || navigation.type === 'goto') return;
		view = readView(addressParams());
		period = readPeriod(addressParams());
	});

	function failure(cause: unknown): ApiError {
		return cause instanceof ApiError ? cause : new ApiError(null);
	}

	async function loadOverview(): Promise<void> {
		try {
			overview = await getTranscoding();
			error = null;
		} catch (cause) {
			error = failure(cause);
		}
	}

	async function loadItems(which: TranscodeGroup): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await listTranscodeItems(which, 1, PAGE_SIZE);
			if (ticket !== asked) return;
			items = found.items;
			total = found.total;
		} catch (cause) {
			if (ticket === asked) error = failure(cause);
		}
	}

	async function more(): Promise<void> {
		if (!items) return;
		loadingMore = true;
		const ticket = asked;
		try {
			const next = Math.floor(items.length / PAGE_SIZE) + 1;
			const found = await listTranscodeItems(group, next, PAGE_SIZE);
			if (ticket !== asked) return;
			// The files move between the pages while they are converted: none of them twice.
			const shown = new Set(items.map((item) => item.id));
			items = [...items, ...found.items.filter((item) => !shown.has(item.id))];
			total = found.total;
		} catch (cause) {
			error = failure(cause);
		} finally {
			loadingMore = false;
		}
	}

	/** A list someone extended with "Mehr laden" stays as it is; what runs is shown above it. */
	function refresh(): void {
		void loadOverview();
		if (items === null || items.length <= PAGE_SIZE) void loadItems(group);
	}

	function changed(): void {
		void loadOverview();
		void loadItems(group);
	}

	async function scan(): Promise<void> {
		scanning = true;
		notice = null;
		try {
			await scanTranscoding();
			changed();
		} catch (cause) {
			const code = transcodingCode(cause);
			if (code === 'disabled') notice = t('transcoding.error.disabled');
			else if (code === 'unreachable')
				notice = t('transcoding.error.unreachable', { reason: problemOf(cause).message ?? '' });
			else notice = t('transcoding.action.failed');
		} finally {
			scanning = false;
		}
	}

	$effect(() => {
		void loadOverview();
	});

	$effect(() => {
		items = null;
		void loadItems(group);
	});

	const busy = $derived((overview?.active.length ?? 0) > 0);

	$effect(() => {
		const timer = setInterval(refresh, busy ? BUSY_EVERY : IDLE_EVERY);
		return () => clearInterval(timer);
	});

	$effect(() => reloadOnLive(refresh, { events: ['transcoding.'] }));

	const line = $derived(overview ? stateLine(overview) : null);
	const scope = $derived(overview ? intro(overview) : null);
	const unused = $derived(
		overview !== null &&
			!overview.enabled &&
			Object.values(overview.counts).every((number) => number === 0)
	);
	/** What runs has its own card above: not listed a second time. */
	const listed = $derived.by(() => {
		const above = new Set(overview?.active.map((item) => item.id));
		return items?.filter((item) => !above.has(item.id)) ?? null;
	});
	const emptyText = $derived.by(() => {
		if (group === 'open' && busy) return t('transcoding.empty.rest');
		if (group === 'done') return t('transcoding.empty.done');
		if (group === 'left') return t('transcoding.empty.left');
		if (overview?.enabled && overview.discovered_at === null) return t('transcoding.empty.reading');
		const none = nothingOpen(overview ?? { target_resolution: 1080, large_gb_per_hour: 0 });
		return t(none.key, none.params);
	});
	const groups = $derived(
		(['open', 'done', 'left'] as const).map((value) => ({
			value,
			label: t(`transcoding.group.${value}`)
		}))
	);
</script>

<PageHeader title={t('transcoding.title')} note={scope ? t(scope.key, scope.params) : undefined}>
	{#snippet actions()}
		<a href={resolve('/settings/transcoding')} class={button.quiet}
			>{t('transcoding.settingsLink')}</a
		>
		{#if overview?.enabled}
			<button type="button" class={button.secondary} disabled={scanning} onclick={scan}>
				{scanning ? t('transcoding.scanning') : t('transcoding.scan')}
			</button>
		{/if}
	{/snippet}
</PageHeader>

{#if notice}
	<p class="mb-4 text-sm text-danger" role="alert">{notice}</p>
{/if}

{#if !overview}
	{#if error}
		<EmptyState
			icon={TriangleAlert}
			text={error.status === null ? t('error.network') : t('error.http', { status: error.status })}
		>
			<button type="button" class={button.secondary} onclick={changed}>{t('common.retry')}</button>
		</EmptyState>
	{:else}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{/if}
{:else if unused}
	<EmptyState icon={Shrink} title={t('transcoding.off.title')} text={t('transcoding.off.text')}>
		<a href={resolve('/settings/transcoding')} class={button.primary}
			>{t('transcoding.off.action')}</a
		>
	</EmptyState>
{:else}
	<div class="mb-6 max-w-xs">
		<Segmented
			label={t('transcoding.view')}
			value={view}
			options={[
				{ value: 'overview', label: t('transcoding.view.overview') },
				{ value: 'stats', label: t('transcoding.view.stats') }
			]}
			onchange={(value) => show(value, period)}
		/>
	</div>
	{#if view === 'stats'}
		<Savings {period} onperiod={(next) => show('stats', next)} />
	{:else}
		<div class="grid max-w-6xl grid-cols-[minmax(0,1fr)] gap-6 uw:max-w-none">
			<Card title={t('transcoding.state.title')}>
				{#if !overview.enabled}
					<p class="text-sm text-fg-muted">{t('transcoding.off.title')}.</p>
				{:else if line}
					<p class="text-sm">
						{t(line.text)}
						{#if line.link === 'connections'}
							<a href={resolve('/settings/connections')} class="link"
								>{t('transcoding.waiting.connections')}</a
							>
						{:else if line.link === 'settings'}
							<a href={resolve('/settings/transcoding')} class="link"
								>{t('transcoding.off.action')}</a
							>
						{/if}
					</p>
					{#if overview.detail}
						<p class="text-xs [overflow-wrap:anywhere] text-fg-muted">{overview.detail}</p>
					{/if}
				{/if}
				<dl class="grid grid-cols-2 gap-4 sm:grid-cols-4">
					<div class="grid gap-0.5">
						<dt class="text-xs text-fg-muted">{t('transcoding.summary.open')}</dt>
						<dd class="font-semibold tabular-nums">
							{t('transcoding.summary.openValue', {
								count: openCount(overview.counts),
								size: formatBytes(overview.open_bytes, i18n.locale)
							})}
						</dd>
					</div>
					<div class="grid gap-0.5">
						<dt class="text-xs text-fg-muted">{t('transcoding.summary.saved')}</dt>
						<dd class="font-semibold tabular-nums">
							{formatBytes(overview.saved_bytes, i18n.locale)}
						</dd>
					</div>
					<div class="grid gap-0.5">
						<dt class="text-xs text-fg-muted">{t('transcoding.summary.done')}</dt>
						<dd class="font-semibold tabular-nums">{overview.counts.done ?? 0}</dd>
					</div>
					<div class="grid gap-0.5">
						<dt class="text-xs text-fg-muted">{t('transcoding.summary.excluded')}</dt>
						<dd class="font-semibold tabular-nums">{overview.excluded}</dd>
					</div>
				</dl>
				{#if overview.checked_at && overview.enabled}
					<p class="text-xs text-fg-muted">
						<time
							datetime={overview.checked_at}
							title={formatDateTime(overview.checked_at, i18n.locale)}
							>{t('transcoding.checked', {
								when: formatRelative(overview.checked_at, i18n.locale)
							})}</time
						>
					</p>
				{/if}
			</Card>

			{#if overview.active.length > 0}
				<Card title={t('transcoding.active.title')} flush>
					<RowList>
						{#each overview.active as item (item.id)}
							<ItemRow {item} onchange={changed} />
						{/each}
					</RowList>
				</Card>
			{/if}

			<Card title={t('transcoding.list.title')} flush>
				<div class="border-b border-border px-4 py-3">
					<div class="max-w-md">
						<Segmented
							label={t('transcoding.group')}
							value={group}
							options={groups}
							onchange={(value) => (group = value)}
						/>
					</div>
				</div>
				{#if listed === null || items === null}
					<p class="px-4 py-3 text-sm text-fg-muted">{t('common.loading')}</p>
				{:else}
					{#if listed.length === 0}
						<p class="px-4 py-3 text-sm text-fg-muted">{emptyText}</p>
					{:else}
						<RowList>
							{#each listed as item (item.id)}
								<ItemRow {item} onchange={changed} />
							{/each}
						</RowList>
					{/if}
					{#if items.length < total}
						<div class="border-t border-border px-4 py-3">
							<button type="button" class={button.secondary} disabled={loadingMore} onclick={more}>
								{loadingMore ? t('common.loading') : t('transcoding.more')}
							</button>
						</div>
					{/if}
				{/if}
			</Card>
		</div>
	{/if}
{/if}
