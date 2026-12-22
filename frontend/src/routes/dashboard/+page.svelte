<script lang="ts">
	import {
		columns,
		getDashboard,
		type ColumnName,
		type Dashboard,
		type OtherApp
	} from '#lib/api/dashboard.ts';
	import Card from '#lib/components/Card.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import { button } from '#lib/components/classes.ts';
	import ItemRow from '#lib/dashboard/ItemRow.svelte';
	import { appName } from '#lib/dashboard/kinds.ts';
	import { formatDays } from '#lib/dashboard/span.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive, queueSources, titleEvents } from '#lib/live/live.ts';
	import { resolve } from '$app/paths';
	import { LayoutPanelTop } from '@lucide/svelte';

	/**
	 * The shared overview of Filmarr and AudioARR (docs/gesamtuebersicht.md): what is stuck, what
	 * loads and what is new, both apps in three columns. The page is for admins and has to be
	 * switched on (Einstellungen → Verbindungen). Filmarr's own part follows the live updates;
	 * AudioARR sends none, so the page asks again every minute.
	 */
	const REFRESH = 60_000;

	let data = $state<Dashboard | null>(null);
	let failed = $state(false);

	async function load(): Promise<void> {
		try {
			data = await getDashboard(i18n.locale);
			failed = false;
		} catch {
			failed = true;
		}
	}

	$effect(() => {
		// The sentences in the items are in the language of the page: a new language, a new load.
		void i18n.locale;
		void load();
		const timer = setInterval(() => void load(), REFRESH);
		const stop = reloadOnLive(() => void load(), {
			events: [...titleEvents, 'problem.', 'action.'],
			sources: queueSources,
			delay: 500
		});
		return () => {
			clearInterval(timer);
			stop();
		};
	});

	const heading: Record<
		ColumnName,
		'dashboard.stuck.title' | 'dashboard.loading.title' | 'dashboard.recent.title'
	> = {
		stuck: 'dashboard.stuck.title',
		loading: 'dashboard.loading.title',
		recent: 'dashboard.recent.title'
	};
	const none: Record<
		ColumnName,
		'dashboard.stuck.none' | 'dashboard.loading.none' | 'dashboard.recent.none'
	> = {
		stuck: 'dashboard.stuck.none',
		loading: 'dashboard.loading.none',
		recent: 'dashboard.recent.none'
	};

	function aboutColumn(column: ColumnName, days: number): string {
		if (column === 'stuck') return t('dashboard.stuck.text');
		if (column === 'loading') return t('dashboard.loading.text');
		return t('dashboard.recent.text', { span: formatDays(days, i18n.locale) });
	}

	const notes: Record<Exclude<OtherApp['state'], 'ok'>, string> = $derived({
		not_set_up: t('dashboard.other.not_set_up'),
		unreachable: t('dashboard.other.unreachable'),
		refused: t('dashboard.other.refused'),
		outdated: t('dashboard.other.outdated'),
		invalid: t('dashboard.other.invalid')
	});
</script>

<PageHeader title={t('dashboard.title')} note={t('dashboard.note')} />

<div class="grid max-w-7xl grid-cols-[minmax(0,1fr)] gap-6 uw:max-w-none">
	{#if failed && !data}
		<div
			class="grid max-w-xl justify-items-start gap-3 rounded-lg border border-border bg-surface-raised px-4 py-4"
			role="alert"
		>
			<p class="text-danger">{t('dashboard.error')}</p>
			<button type="button" onclick={load} class={button.primary}>{t('common.retry')}</button>
		</div>
	{:else if !data}
		<p class="text-fg-muted">{t('common.loading')}</p>
	{:else if !data.enabled}
		<EmptyState
			icon={LayoutPanelTop}
			title={t('dashboard.off.title')}
			text={t('dashboard.off.text')}
		>
			<a href={resolve('/settings/connections')} class={button.primary}>
				{t('dashboard.off.open')}
			</a>
		</EmptyState>
	{:else}
		{#if data.other && data.other.state !== 'ok'}
			<div
				class="grid gap-1 rounded-lg border border-border bg-surface-raised px-4 py-3 text-sm"
				role="status"
			>
				<p class="font-semibold text-warn">
					{t('dashboard.other.title', { app: appName(data.other.app) })}
				</p>
				<p class="text-fg-muted">{notes[data.other.state]}</p>
				{#if data.other.message && data.other.state !== 'not_set_up'}
					<p class="text-xs [overflow-wrap:anywhere] text-fg-faint">{data.other.message}</p>
				{/if}
				<p>
					<a href={resolve('/settings/connections')} class="link">
						{data.other.state === 'not_set_up'
							? t('dashboard.other.connect')
							: t('dashboard.other.check')}
					</a>
				</p>
			</div>
		{/if}

		<div class="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-3">
			{#each columns as name (name)}
				{@const column = data[name]}
				<Card title={t(heading[name])} text={aboutColumn(name, data.new_days)} flush>
					{#snippet actions()}
						<span class="text-fg-muted tabular-nums">{column.total}</span>
					{/snippet}
					{#if column.items.length === 0}
						<p class="px-4 py-4 text-sm text-fg-muted">{t(none[name])}</p>
					{:else}
						<RowList label={t(heading[name])}>
							{#each column.items as item (`${item.app}:${item.id}`)}
								<ItemRow {item} column={name} />
							{/each}
						</RowList>
						{#if column.total > column.items.length}
							<p class="border-t border-border px-4 py-2.5 text-xs text-fg-muted">
								{t('dashboard.more', { count: column.total - column.items.length })}
							</p>
						{/if}
					{/if}
				</Card>
			{/each}
		</div>
	{/if}
</div>
