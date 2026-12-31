<script lang="ts">
	import {
		convertTitle,
		excludeTitle,
		getTranscodingTitle,
		includeTitle,
		transcodingCode,
		type TranscodingTitle
	} from '#lib/api/transcoding.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import Card from '#lib/components/Card.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import { button } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { reloadOnLive } from '#lib/live/live.ts';
	import { resolve } from '$app/paths';
	import ItemRow from './ItemRow.svelte';
	import { canConvert } from './words.ts';

	/**
	 * The files of a title above the target resolution, on its page: convert them now, or never.
	 * Nothing is shown while converting is switched off (and for readers, who cannot ask).
	 */
	let { titleId }: { titleId: number } = $props();

	const BUSY_EVERY = 10_000;

	let shown = $state<TranscodingTitle | null>(null);
	let busy = $state(false);
	let problem = $state<string | null>(null);

	async function load(id: number): Promise<void> {
		try {
			const found = await getTranscodingTitle(id);
			if (id === titleId) shown = found;
		} catch {
			// Without an answer the card stays as it is, or away.
		}
	}

	async function act(action: (id: number) => Promise<TranscodingTitle>): Promise<void> {
		busy = true;
		problem = null;
		const id = titleId;
		try {
			const found = await action(id);
			if (id === titleId) shown = found;
		} catch (cause) {
			const code = transcodingCode(cause);
			if (code === 'disabled') problem = t('transcoding.error.disabled');
			else if (code === 'unreachable')
				problem = t('transcoding.error.unreachable', { reason: problemOf(cause).message ?? '' });
			else problem = t('transcoding.action.failed');
		} finally {
			busy = false;
		}
	}

	$effect(() => {
		shown = null;
		problem = null;
		void load(titleId);
	});

	$effect(() => {
		const id = titleId;
		return reloadOnLive(() => void load(id), {
			events: ['transcoding.'],
			filter: (event) => event.title_id === id
		});
	});

	const running = $derived(
		shown?.items.some((item) => item.state === 'running' || item.state === 'replacing') ?? false
	);

	$effect(() => {
		if (!running) return;
		const timer = setInterval(() => void load(titleId), BUSY_EVERY);
		return () => clearInterval(timer);
	});

	const askable = $derived(shown?.items.filter(canConvert) ?? []);
</script>

{#if shown?.enabled}
	<Card title={t('transcoding.card.title')} text={t('transcoding.card.text')} flush>
		{#if shown.excluded}
			<p class="px-4 py-3 text-sm text-fg-muted">{t('transcoding.card.excluded')}</p>
		{:else if shown.items.length === 0}
			<p class="px-4 py-3 text-sm text-fg-muted">{t('transcoding.card.none')}</p>
		{/if}
		{#if shown.items.length > 0}
			<RowList>
				{#each shown.items as item (item.id)}
					<ItemRow {item} named={false} onchange={() => void load(titleId)} />
				{/each}
			</RowList>
		{/if}
		<div class="flex flex-wrap items-center gap-2 border-t border-border px-4 py-3">
			{#if shown.excluded}
				<button
					type="button"
					class={button.smallSecondary}
					disabled={busy}
					onclick={() => act(includeTitle)}>{t('transcoding.action.include')}</button
				>
			{:else}
				{#if askable.length > 1}
					<button
						type="button"
						class={button.smallSecondary}
						title={t('transcoding.action.convert.hint')}
						disabled={busy}
						onclick={() => act(convertTitle)}>{t('transcoding.card.convert')}</button
					>
				{/if}
				<button
					type="button"
					class={button.smallQuiet}
					disabled={busy}
					onclick={() => act(excludeTitle)}>{t('transcoding.action.exclude')}</button
				>
			{/if}
			<a href={resolve('/transcoding')} class="ml-auto text-sm link">{t('transcoding.card.all')}</a>
			{#if problem}
				<p class="basis-full text-sm text-danger" role="alert">{problem}</p>
			{/if}
		</div>
	</Card>
{/if}
