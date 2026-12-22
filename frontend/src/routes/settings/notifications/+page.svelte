<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import { channelNames, listChannels, type Channel } from '#lib/api/notifications.ts';
	import { getSection, type GeneralSettings } from '#lib/api/settings.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import RowList from '#lib/components/RowList.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { channelForms, fieldLabels, language } from '#lib/notifications/channels.ts';
	import DeliveryLog from '#lib/notifications/DeliveryLog.svelte';
	import PushDevices from '#lib/notifications/PushDevices.svelte';
	import RulesCard from '#lib/notifications/RulesCard.svelte';
	import { summaryForm } from '#lib/notifications/summary.ts';
	import SummaryPlan from '#lib/notifications/SummaryPlan.svelte';
	import {
		channelLabel,
		channelState,
		channelStateLabel,
		channelStateTone
	} from '#lib/notifications/rules.ts';
	import SectionForm from '#lib/settings/SectionForm.svelte';
	import { resolve } from '$app/paths';
	import { onMount } from 'svelte';

	// The channels as the backend sees them (on, groups, what is missing). Every form saves its
	// own section; afterwards the channels are loaded again, so overview and rules stay current.
	let channels = $state<Channel[] | null>(null);
	let error = $state<ApiError | null>(null);
	/** Address for links from "Allgemein": `null` while it is not known. */
	let address = $state<string | null>(null);
	/** Counts the saves of the weekly summary, so its next date is loaded again. */
	let summarySaves = $state(0);

	async function loadChannels(): Promise<void> {
		try {
			channels = await listChannels();
			error = null;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	async function loadAddress(): Promise<void> {
		try {
			address = (await getSection<GeneralSettings>('general')).public_url;
		} catch {
			address = null;
		}
	}

	onMount(() => {
		void loadChannels();
		void loadAddress();
	});

	function byName(name: string): Channel | undefined {
		return channels?.find((channel) => channel.name === name);
	}

	function label(name: string): string {
		const key = channelLabel(name);
		return key ? t(key) : name;
	}

	function missing(channel: Channel): string {
		return channel.unready
			.map((field) => (field in fieldLabels ? t(fieldLabels[field]) : field))
			.join(', ');
	}

	function anchor(name: string): string {
		return `notify-${name}`;
	}
</script>

{#if error}
	<div
		class="grid justify-items-start gap-3 rounded-lg border border-border bg-surface-raised px-4 py-4"
		role="alert"
	>
		<p class="text-danger">
			{t('notifications.overview.loadFailed')}
			{error.status === null ? t('error.network') : t('error.http', { status: error.status })}
		</p>
		<button type="button" onclick={loadChannels} class={button.primary}>
			{t('common.retry')}
		</button>
	</div>
{/if}

<Card
	id="notifications-overview"
	title={t('notifications.overview.title')}
	text={t('notifications.overview.text')}
	flush
>
	{#if channels === null}
		<p class="px-4 py-4 text-fg-muted">{t('common.loading')}</p>
	{:else}
		<RowList label={t('notifications.overview.title')}>
			{#each channels as channel (channel.name)}
				{@const state = channelState(channel)}
				<li class="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
					<a href={`#${anchor(channel.name)}`} class="min-w-24 font-medium link">
						{label(channel.name)}
					</a>
					<StatusBadge label={t(channelStateLabel[state])} tone={channelStateTone[state]} />
					{#if state === 'incomplete'}
						<span class="text-sm text-fg-muted">
							{t('notifications.missing', { fields: missing(channel) })}
						</span>
					{/if}
				</li>
			{/each}
		</RowList>
	{/if}
</Card>

<SectionForm def={language}>
	{#snippet after()}
		{#if address === ''}
			<p class="rounded-md border border-warn px-3 py-2 text-sm text-warn" role="status">
				{t('notifications.noAddress')}
				<a href={resolve('/settings/general')} class="link">{t('notifications.noAddress.link')}</a>
			</p>
		{:else if address}
			<p class="text-sm text-fg-muted">
				{t('notifications.address', { address })}
			</p>
		{/if}
	{/snippet}
</SectionForm>

{#each channelNames as name (name)}
	<div id={anchor(name)} class="min-w-0 scroll-mt-20">
		<SectionForm def={channelForms[name]} onsaved={loadChannels}>
			{#snippet after()}
				{@const channel = byName(name)}
				{#if channel && channelState(channel) === 'incomplete'}
					<p class="rounded-md border border-warn px-3 py-2 text-sm text-warn" role="status">
						{t('notifications.incomplete', { fields: missing(channel) })}
					</p>
				{/if}
				{#if name === 'push'}
					<PushDevices onchange={loadChannels} />
				{/if}
			{/snippet}
		</SectionForm>
	</div>
{/each}

{#if channels}
	<RulesCard {channels} onsaved={loadChannels} />
{/if}

<div id="notify-summary" class="min-w-0 scroll-mt-20">
	<SectionForm def={summaryForm} onsaved={() => (summarySaves += 1)}>
		{#snippet after()}
			<SummaryPlan {channels} version={summarySaves} />
		{/snippet}
	</SectionForm>
</div>

<DeliveryLog />
