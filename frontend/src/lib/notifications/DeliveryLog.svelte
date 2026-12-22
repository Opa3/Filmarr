<script lang="ts">
	import { listDeliveries, type Delivery, type DeliveryStatus } from '#lib/api/notifications.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import RowList from '#lib/components/RowList.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { channelLabel, deliveryLabel, deliveryTone, recipientOf } from './rules.ts';

	/**
	 * The log of the notifications: every delivery with its outcome, newest first, all or only
	 * the failed ones. Test messages are not part of it: they go out without an event.
	 */

	const PAGE = 50;
	type Filter = 'all' | 'failed';

	let filter = $state<Filter>('all');
	let deliveries = $state<Delivery[] | null>(null);
	let more = $state(false);
	let problem = $state<string | null>(null);

	function status(): DeliveryStatus | undefined {
		return filter === 'failed' ? 'failed' : undefined;
	}

	async function load(): Promise<void> {
		try {
			const loaded = await listDeliveries({ status: status(), limit: PAGE });
			deliveries = loaded;
			more = loaded.length === PAGE;
			problem = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		}
	}

	async function loadMore(): Promise<void> {
		if (!deliveries) return;
		try {
			const loaded = await listDeliveries({
				status: status(),
				limit: PAGE,
				offset: deliveries.length
			});
			const known = new Set(deliveries.map((delivery) => delivery.id));
			deliveries.push(...loaded.filter((delivery) => !known.has(delivery.id)));
			more = loaded.length === PAGE;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		}
	}

	$effect(() => {
		void filter;
		void load();
	});

	function channelName(name: string): string {
		const key = channelLabel(name);
		return key ? t(key) : name;
	}
</script>

<Card
	id="notifications-log"
	title={t('notifications.log.title')}
	text={t('notifications.log.text')}
>
	{#snippet actions()}
		<button type="button" onclick={load} class={button.quiet}>
			{t('notifications.log.reload')}
		</button>
	{/snippet}

	<div class="max-w-xs">
		<Segmented
			label={t('notifications.log.show')}
			value={filter}
			options={[
				{ value: 'all', label: t('notifications.log.all') },
				{ value: 'failed', label: t('notifications.log.onlyFailed') }
			]}
			onchange={(choice) => (filter = choice)}
		/>
	</div>

	{#if problem}
		<p class="text-sm text-danger" role="alert">{problem}</p>
	{/if}
	{#if deliveries === null && !problem}
		<p class="text-fg-muted">{t('common.loading')}</p>
	{:else if deliveries && deliveries.length === 0}
		<p class="rounded-lg border border-dashed border-border px-4 py-6 text-center text-fg-muted">
			{filter === 'failed' ? t('notifications.log.emptyFailed') : t('notifications.log.empty')}
		</p>
	{:else if deliveries}
		<RowList framed label={t('notifications.log.title')}>
			{#each deliveries as delivery (delivery.id)}
				{@const recipient = recipientOf(delivery)}
				<li class="grid gap-1 px-3 py-2">
					<div class="flex flex-wrap items-center gap-x-3 gap-y-1">
						<span class="min-w-0 font-medium [overflow-wrap:anywhere]">{delivery.title}</span>
						<StatusBadge
							label={t(deliveryLabel[delivery.status])}
							tone={deliveryTone[delivery.status]}
						/>
						<time
							class="ml-auto text-sm text-fg-muted"
							datetime={delivery.updated_at}
							title={formatDateTime(delivery.updated_at, i18n.locale)}
						>
							{formatRelative(delivery.updated_at, i18n.locale)}
						</time>
					</div>
					<p class="text-sm text-fg-muted">
						{channelName(delivery.channel)}
						{#if recipient}
							· {t(recipient.key, { name: recipient.name ?? '' })}
						{/if}
						{#if delivery.attempts > 1}
							· {t('notifications.log.attempts', { attempts: delivery.attempts })}
						{/if}
						· <span class="font-mono text-xs">{delivery.event_type}</span>
					</p>
					{#if delivery.error && delivery.status !== 'sent'}
						<p
							class={[
								'font-mono text-xs [overflow-wrap:anywhere]',
								delivery.status === 'failed' ? 'text-danger' : 'text-fg-muted'
							]}
						>
							{delivery.error}
						</p>
					{/if}
				</li>
			{/each}
		</RowList>
		{#if more}
			<button type="button" onclick={loadMore} class={[button.secondary, 'justify-self-start']}>
				{t('notifications.log.more')}
			</button>
		{/if}
	{/if}
</Card>
