<script lang="ts">
	import {
		getAiCalls,
		getAiUsage,
		type AiCall,
		type AiCallStatus,
		type AiUsage
	} from '#lib/api/ai.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import RowList from '#lib/components/RowList.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import type { Tone } from '#lib/components/tone.ts';
	import { formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { MessageKey } from '#lib/i18n/translate.ts';

	/**
	 * What the AI has used (tokens in 24 hours, the estimated cost of the month) against the
	 * limits of the form above, and its latest calls (docs/ki.md).
	 */
	let {
		version = 0
	}: {
		/** Rises when the settings were saved: the limits may have changed. */
		version?: number;
	} = $props();

	let usage = $state<AiUsage | null>(null);
	let calls = $state<AiCall[]>([]);
	let problem = $state<string | null>(null);

	async function load(): Promise<void> {
		try {
			[usage, calls] = await Promise.all([getAiUsage(), getAiCalls(10)]);
			problem = null;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		}
	}

	$effect(() => {
		void version;
		void load();
	});

	const number = $derived(new Intl.NumberFormat(i18n.locale));

	function amount(value: number | null, used: number): string {
		return value === null
			? t('ai.usage.noLimit', { used: number.format(used) })
			: t('ai.usage.of', { used: number.format(used), limit: number.format(value) });
	}

	function dollars(value: number): string {
		return new Intl.NumberFormat(i18n.locale, {
			style: 'currency',
			currency: 'USD',
			minimumFractionDigits: 2
		}).format(value);
	}

	const tones: Record<AiCallStatus, Tone> = {
		ok: 'ok',
		invalid: 'warn',
		refused: 'warn',
		truncated: 'warn',
		error: 'danger',
		limit: 'warn'
	};

	const featureLabels: Record<string, MessageKey> = {
		suggestions: 'ai.feature.suggestions',
		ask: 'ai.feature.ask',
		advice: 'ai.feature.advice'
	};

	function featureLabel(feature: string): string {
		const key = featureLabels[feature];
		return key ? t(key) : feature;
	}
</script>

<Card id="ai-usage" title={t('ai.usage.title')} text={t('ai.usage.text')}>
	{#if problem}
		<p class="text-sm text-danger" role="alert">{problem}</p>
	{:else if usage === null}
		<p class="text-sm text-fg-muted">{t('common.loading')}</p>
	{:else if !usage.configured}
		<p class="text-sm text-fg-muted">{t('ai.usage.none')}</p>
	{:else}
		<dl class="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
			<div>
				<dt class="text-fg-muted">{t('ai.usage.provider')}</dt>
				<dd class="font-medium">{usage.provider}</dd>
			</div>
			<div>
				<dt class="text-fg-muted">{t('ai.usage.model')}</dt>
				<dd class="font-medium">{usage.model}</dd>
			</div>
			<div>
				<dt class="text-fg-muted">{t('ai.usage.tokens')}</dt>
				<dd class="font-medium">{amount(usage.max_tokens_per_day, usage.tokens_24h)}</dd>
				<dd class="text-fg-muted">{t('ai.usage.calls', { count: usage.calls_24h })}</dd>
			</div>
			<div>
				<dt class="text-fg-muted">{t('ai.usage.cost')}</dt>
				<dd class="font-medium">
					{usage.max_cost_per_month_usd === null
						? dollars(usage.cost_month_usd)
						: t('ai.usage.of', {
								used: dollars(usage.cost_month_usd),
								limit: dollars(usage.max_cost_per_month_usd)
							})}
				</dd>
				<dd class="text-fg-muted">{t('ai.usage.costNote')}</dd>
			</div>
		</dl>
	{/if}
</Card>

<Card id="ai-calls" title={t('ai.calls.title')} text={t('ai.calls.text')} flush>
	{#snippet actions()}
		<button type="button" class={button.secondary} onclick={load}>{t('ai.calls.refresh')}</button>
	{/snippet}
	{#if calls.length === 0}
		<p class="px-4 py-4 text-sm text-fg-muted">{t('ai.calls.empty')}</p>
	{:else}
		<RowList label={t('ai.calls.title')}>
			{#each calls as call (call.id)}
				<li class="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2">
					<span class="font-medium">{featureLabel(call.feature)}</span>
					<StatusBadge
						label={t(`ai.status.${call.status}` as MessageKey)}
						tone={tones[call.status]}
					/>
					<span class="text-fg-muted">
						{t('ai.calls.tokens', {
							tokens: number.format(call.input_tokens + call.output_tokens)
						})}
					</span>
					<span class="ml-auto text-fg-muted">{formatRelative(call.created_at, i18n.locale)}</span>
					{#if call.error}
						<span class="basis-full text-fg-muted">{call.error}</span>
					{/if}
				</li>
			{/each}
		</RowList>
	{/if}
</Card>
