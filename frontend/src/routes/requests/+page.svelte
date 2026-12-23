<script lang="ts">
	import { addressParams } from '#lib/address.ts';
	import { ApiError } from '#lib/api/client.ts';
	import {
		listRequests,
		requestFilters,
		type RequestEntry,
		type RequestFilter
	} from '#lib/api/requests.ts';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import RequestRow from '#lib/requests/RequestRow.svelte';
	import {
		isRequestFiltered,
		noRequestFilters,
		readRequestFilters,
		requestFilterSearch,
		toRequestQuery,
		type RequestFilters
	} from '#lib/requests/filters.ts';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { untrack } from 'svelte';
	import { Inbox, SearchX, X } from '@lucide/svelte';

	const PAGE_SIZE = 50;

	let filters = $state<RequestFilters>(readRequestFilters(addressParams()));
	let items = $state<RequestEntry[] | null>(null);
	let total = $state(0);
	let error = $state<ApiError | null>(null);
	let loadingMore = $state(false);
	/** Only the newest answer counts when filters change quickly. */
	let asked = 0;

	function change(next: Partial<RequestFilters>): void {
		filters = { ...filters, ...next };
		// eslint-disable-next-line svelte/no-navigation-without-resolve -- resolved, plus a query
		void goto(`${resolve('/requests')}${requestFilterSearch(filters)}`, {
			replace: true,
			shallow: true
		});
	}

	async function load(current: RequestFilters, count = PAGE_SIZE): Promise<void> {
		const ticket = ++asked;
		try {
			const found = await listRequests(toRequestQuery(current, Math.min(200, count)));
			if (ticket !== asked) return;
			items = found.items;
			total = found.total;
			error = null;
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
			const found = await listRequests(toRequestQuery(filters, PAGE_SIZE, items.length));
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

	/** After a decision: the list as far as it was shown, with the new state. */
	function decided(): void {
		void load(filters, items?.length ?? PAGE_SIZE);
	}

	$effect(() => {
		const current = filters;
		void load(current);
		// A new request, a decision here, in Seerr or by Hermes, a title that arrives.
		return reloadOnLive(
			() =>
				void load(
					current,
					untrack(() => items?.length ?? PAGE_SIZE)
				),
			{
				events: ['request.', 'action.request_', 'title.available', 'title.imported']
			}
		);
	});

	const onlyLabels: Record<RequestFilter, string> = $derived({
		all: t('requests.only.all'),
		waiting: t('requests.only.waiting'),
		working: t('requests.only.working'),
		there: t('requests.only.there'),
		problem: t('requests.only.problem')
	});
</script>

<PageHeader title={t('requests.title')} note={items ? t('requests.count', { total }) : undefined} />

<div class="grid grid-cols-[minmax(0,1fr)] gap-5">
	<div class="flex flex-wrap items-end gap-x-4 gap-y-3">
		<div class="w-[30rem] max-w-full">
			<Segmented
				label={t('requests.only')}
				value={filters.only}
				options={requestFilters.map((value) => ({ value, label: onlyLabels[value] }))}
				onchange={(only) => change({ only })}
			/>
		</div>
		<div class="w-56 max-w-full">
			<Segmented
				label={t('titles.kind')}
				value={filters.kind}
				options={[
					{ value: 'all', label: t('titles.kind.all') },
					{ value: 'movie', label: t('titles.kind.movies') },
					{ value: 'series', label: t('titles.kind.seriesPlural') }
				]}
				onchange={(kind) => change({ kind })}
			/>
		</div>
		{#if filters.person}
			<button
				type="button"
				class="inline-flex h-10 max-w-full min-w-0 items-center gap-2 rounded-md border border-border px-3 text-sm hover:bg-surface-sunken"
				onclick={() => change({ person: '' })}
			>
				<span class="truncate">{t('requests.person', { person: filters.person })}</span>
				<X class="size-4 shrink-0 text-fg-muted" aria-hidden="true" />
				<span class="sr-only">{t('requests.person.clear')}</span>
			</button>
		{/if}
	</div>

	{#if error && !items}
		<EmptyState icon={SearchX} text={t('requests.error')}>
			<button type="button" class={button.secondary} onclick={() => load(filters)}
				>{t('common.retry')}</button
			>
		</EmptyState>
	{:else if items === null}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{:else if items.length === 0 && isRequestFiltered(filters)}
		<EmptyState icon={SearchX} title={t('requests.none.title')} text={t('requests.none.text')}>
			<button type="button" class={button.secondary} onclick={() => change(noRequestFilters)}
				>{t('requests.reset')}</button
			>
		</EmptyState>
	{:else if items.length === 0}
		<EmptyState icon={Inbox} title={t('requests.empty.title')} text={t('requests.empty.text')} />
	{:else}
		<RowList framed label={t('requests.title')}>
			{#each items as request (request.id)}
				<RequestRow {request} ondecided={decided} onperson={(person) => change({ person })} />
			{/each}
		</RowList>

		{#if items.length < total}
			<div class="flex justify-center">
				<button type="button" class={button.secondary} disabled={loadingMore} onclick={more}>
					{loadingMore ? t('common.loading') : t('requests.more', { shown: items.length, total })}
				</button>
			</div>
		{/if}
	{/if}
</div>
