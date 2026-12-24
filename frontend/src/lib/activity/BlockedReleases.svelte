<script lang="ts">
	import {
		alreadyLifted,
		listBlocked,
		unblock,
		type BlockedRelease,
		type Blocklist
	} from '#lib/api/blocklist.ts';
	import Card from '#lib/components/Card.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import { resolve } from '$app/paths';
	import {
		findBlocked,
		FIRST_ROWS,
		MORE_ROWS,
		rowKey,
		serviceNames,
		whyBlocked
	} from './blocklist.ts';

	/**
	 * The releases Radarr and Sonarr do not load any more, with the reason, and a button per
	 * release that lets it be loaded again. For admins: the page leaves it out for a reader.
	 */
	let list = $state<Blocklist | null>(null);
	let failed = $state(false);
	let query = $state('');
	let limit = $state(FIRST_ROWS);
	let busy = $state<string | null>(null);
	let problems = $state<Record<string, string>>({});
	/** What was let go last, for the line that says so. */
	let lifted = $state<{ release: string; service: string } | null>(null);

	async function load(): Promise<void> {
		try {
			list = await listBlocked();
			failed = false;
		} catch {
			failed = true;
		}
	}

	$effect(() => {
		void load();
		return reloadOnLive(() => void load(), {
			events: [
				'download.failed',
				'action.download_removed',
				'action.file_replaced',
				'action.release_grabbed',
				'action.release_unblocked',
				'problem.healed'
			]
		});
	});

	async function lift(blocked: BlockedRelease): Promise<void> {
		const key = rowKey(blocked);
		busy = key;
		lifted = null;
		delete problems[key];
		try {
			await unblock(blocked).catch((error: unknown) => {
				if (!alreadyLifted(error)) throw error;
			});
			lifted = {
				release: blocked.release ?? t('activity.blocklist.unnamed'),
				service: serviceNames[blocked.service]
			};
			if (list) list.items = list.items.filter((item) => rowKey(item) !== key);
		} catch {
			problems[key] = t('activity.blocklist.failed', { service: serviceNames[blocked.service] });
		} finally {
			busy = null;
		}
	}

	const items = $derived(list?.items ?? []);
	const found = $derived(findBlocked(items, query));
	const shown = $derived(found.slice(0, limit));
</script>

<Card title={t('activity.blocklist.title')} text={t('activity.blocklist.text')} flush>
	{#snippet actions()}
		{#if items.length > FIRST_ROWS}
			<input
				type="search"
				class={[input, 'w-56 max-w-full']}
				bind:value={query}
				oninput={() => (limit = FIRST_ROWS)}
				placeholder={t('activity.blocklist.search')}
				aria-label={t('activity.blocklist.search')}
				autocomplete="off"
			/>
		{/if}
	{/snippet}
	{#if list === null && failed}
		<div class="flex flex-wrap items-center gap-3 px-4 py-4 text-sm">
			<span class="text-fg-muted">{t('activity.blocklist.error')}</span>
			<button type="button" class={button.secondary} onclick={load}>{t('common.retry')}</button>
		</div>
	{:else if list === null}
		<p class="px-4 py-4 text-sm text-fg-muted">{t('common.loading')}</p>
	{:else}
		{#each list.failed as { service } (service)}
			<p class="border-b border-border px-4 py-3 text-sm text-warn">
				{t('activity.blocklist.away', { service: serviceNames[service] })}
			</p>
		{/each}
		{#if lifted}
			<p
				class="border-b border-border px-4 py-3 text-sm [overflow-wrap:anywhere] text-ok"
				role="status"
			>
				{t('activity.blocklist.lifted', lifted)}
			</p>
		{/if}
		{#if items.length === 0}
			{#if list.failed.length === 0}
				<p class="px-4 py-4 text-sm text-fg-muted">{t('activity.blocklist.empty')}</p>
			{/if}
		{:else if found.length === 0}
			<p class="px-4 py-4 text-sm text-fg-muted">{t('activity.blocklist.noMatch')}</p>
		{:else}
			<RowList label={t('activity.blocklist.title')}>
				{#each shown as item (rowKey(item))}
					{@const key = rowKey(item)}
					{@const why = whyBlocked(item)}
					<li class="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4 py-3">
						<div class="grid min-w-0 flex-1 basis-64 gap-0.5">
							<p class="font-medium [overflow-wrap:anywhere]">
								{item.release ?? t('activity.blocklist.unnamed')}
							</p>
							{#if item.title}
								<p>
									<a href={resolve('/titles/[id]', { id: String(item.title.id) })} class="link"
										>{item.title.name}</a
									>
								</p>
							{/if}
							{#if why}
								<p class="[overflow-wrap:anywhere] text-fg-muted">
									{'key' in why ? t(why.key, why.params) : why.text}
								</p>
							{/if}
							<p class="flex flex-wrap gap-x-2 text-xs text-fg-muted">
								<span>{serviceNames[item.service]}</span>
								{#if item.indexer}<span>{item.indexer}</span>{/if}
								{#if item.quality}<span>{item.quality}</span>{/if}
								{#if item.blocked_at}
									<time
										datetime={item.blocked_at}
										title={formatDateTime(item.blocked_at, i18n.locale)}
										>{formatRelative(item.blocked_at, i18n.locale)}</time
									>
								{/if}
							</p>
							{#if problems[key]}
								<p class="text-danger" role="alert">{problems[key]}</p>
							{/if}
						</div>
						<button
							type="button"
							class={button.smallSecondary}
							disabled={busy !== null}
							aria-label={t('activity.blocklist.liftOne', {
								release: item.release ?? t('activity.blocklist.unnamed')
							})}
							title={t('activity.blocklist.lift.hint', { service: serviceNames[item.service] })}
							onclick={() => lift(item)}>{t('activity.blocklist.lift')}</button
						>
					</li>
				{/each}
			</RowList>
			{#if found.length > shown.length}
				<div class="flex justify-center border-t border-border px-4 py-3">
					<button type="button" class={button.secondary} onclick={() => (limit += MORE_ROWS)}
						>{t('activity.blocklist.more', { shown: shown.length, total: found.length })}</button
					>
				</div>
			{/if}
		{/if}
		{#each list.more as service (service)}
			<p class="border-t border-border px-4 py-3 text-xs text-fg-muted">
				{t('activity.blocklist.cut', { service: serviceNames[service] })}
			</p>
		{/each}
	{/if}
</Card>
