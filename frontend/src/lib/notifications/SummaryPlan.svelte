<script lang="ts">
	import {
		getSummaryPlan,
		sendSummary,
		type Channel,
		type SummaryPlan,
		type SummarySent
	} from '#lib/api/notifications.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import { button } from '#lib/components/classes.ts';
	import { formatDateTime } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { channelLabel } from './rules.ts';
	import { atServer, summaryChannels } from './summary.ts';

	/**
	 * Below the form of the weekly summary: when the next one goes out and over which channels,
	 * and "Jetzt eine senden" with the text that went out. `version` changes after the form was
	 * saved, so the next date is loaded again.
	 */
	let { channels, version = 0 }: { channels: readonly Channel[] | null; version?: number } =
		$props();

	let plan = $state<SummaryPlan | null>(null);
	let sending = $state(false);
	let sent = $state<SummarySent | null>(null);
	let problem = $state<string | null>(null);

	async function load(): Promise<void> {
		try {
			plan = await getSummaryPlan();
		} catch {
			plan = null;
		}
	}

	$effect(() => {
		void version;
		void load();
	});

	const ways = $derived(channels ? summaryChannels(channels) : []);

	function label(name: string): string {
		const key = channelLabel(name);
		return key ? t(key) : name;
	}

	async function send(): Promise<void> {
		if (sending) return;
		sending = true;
		problem = null;
		try {
			sent = await sendSummary();
			void load();
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		} finally {
			sending = false;
		}
	}
</script>

<div class="grid min-w-0 gap-3 border-t border-border pt-3">
	{#if plan?.demo}
		<p class="rounded-md border border-warn px-3 py-2 text-sm text-warn" role="status">
			{t('notifications.summary.demo')}
		</p>
	{/if}
	{#if plan?.enabled && plan.next_at}
		<p class="text-sm">
			{t('notifications.summary.next', {
				date: atServer(plan.next_at, plan.zone, i18n.locale),
				zone: plan.zone
			})}
		</p>
	{:else if plan}
		<p class="text-sm text-fg-muted">{t('notifications.summary.off')}</p>
	{/if}
	{#if channels}
		{#if ways.length > 0}
			<p class="text-sm text-fg-muted">
				{t('notifications.summary.ways', {
					channels: ways.map((way) => label(way.name)).join(', ')
				})}
			</p>
		{:else}
			<p class="rounded-md border border-warn px-3 py-2 text-sm text-warn" role="status">
				{t('notifications.summary.noWay')}
			</p>
		{/if}
	{/if}
	{#if plan?.last_at}
		<p class="text-sm text-fg-muted">
			{t('notifications.summary.last', { date: formatDateTime(plan.last_at, i18n.locale) })}
		</p>
	{/if}

	<div class="flex flex-wrap items-center gap-3">
		<button type="button" class={button.secondary} disabled={sending} onclick={send}>
			{sending ? t('notifications.summary.sending') : t('notifications.summary.send')}
		</button>
		{#if problem}
			<span class="text-sm text-danger" role="alert">{problem}</span>
		{:else if sent}
			<span class="text-sm text-fg-muted" role="status">
				{#if sent.demo}
					{t('notifications.summary.sent.demo')}
				{:else if sent.sent}
					{t('notifications.summary.sent', {
						channels: sent.channels.map((name) => label(name)).join(', ')
					})}
				{:else}
					{t('notifications.summary.sent.nowhere')}
				{/if}
			</span>
		{/if}
	</div>

	{#if sent}
		<figure class="grid min-w-0 gap-1">
			<figcaption class="text-xs font-semibold tracking-wide text-fg-muted uppercase">
				{sent.title}
			</figcaption>
			<pre
				class="min-w-0 overflow-x-auto rounded-md border border-border bg-surface-sunken px-3 py-2 font-sans text-sm whitespace-pre-wrap">{sent.text}</pre>
		</figure>
	{/if}
</div>
