<script lang="ts">
	import { convertItem, transcodingCode, type TranscodeItem } from '#lib/api/transcoding.ts';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { button } from '#lib/components/classes.ts';
	import { formatBytes, formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import Progress from '#lib/titles/Progress.svelte';
	import { resolve } from '$app/paths';
	import { badge, canConvert, why } from './words.ts';

	/**
	 * One film or episode file: what it is, where it stands, why it waits, and the button to
	 * convert it now. `named` shows the title; on the title page only the episode matters.
	 */
	let {
		item,
		named = true,
		onchange
	}: { item: TranscodeItem; named?: boolean; onchange: () => void } = $props();

	let busy = $state(false);
	let failed = $state<string | null>(null);

	const tag = $derived(badge(item));
	const reason = $derived(why(item, (iso) => formatDateTime(iso, i18n.locale)));
	const size = $derived(formatBytes(item.size_bytes, i18n.locale));
	const saved = $derived(
		item.state === 'done' && item.size_after !== null ? item.size_bytes - item.size_after : 0
	);
	const title = $derived(named ? item.name : item.label || t('transcoding.title'));

	async function ask(): Promise<void> {
		busy = true;
		failed = null;
		try {
			await convertItem(item.id);
			onchange();
		} catch (cause) {
			failed =
				transcodingCode(cause) === 'disabled'
					? t('transcoding.error.disabled')
					: t('transcoding.action.failed');
		} finally {
			busy = false;
		}
	}
</script>

<li class="flex min-w-0 flex-wrap items-start gap-x-4 gap-y-2 px-4 py-3">
	<span class="grid min-w-0 flex-1 gap-1.5">
		{#if named || item.label}
			<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
				{#if named && item.title_id !== null}
					<a
						href={resolve('/titles/[id]', { id: String(item.title_id) })}
						class="truncate font-semibold hover:underline">{title}</a
					>
				{:else}
					<span class="truncate font-semibold">{title}</span>
				{/if}
				{#if named && item.label}
					<span class="text-xs text-fg-muted">{item.label}</span>
				{/if}
			</span>
		{/if}
		<span class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
			<StatusBadge label={t(tag.label)} tone={tag.tone} />
			{#if item.width > 0}
				<span class="tabular-nums">{item.width}×{item.height}</span>
			{/if}
			<span class="tabular-nums">
				{size}{#if item.state === 'done' && item.size_after !== null}
					→ {formatBytes(item.size_after, i18n.locale)}{/if}
			</span>
			{#if saved > 0}
				<span>{t('transcoding.item.saved', { size: formatBytes(saved, i18n.locale) })}</span>
			{/if}
			{#if item.finished_at}
				<time datetime={item.finished_at} title={formatDateTime(item.finished_at, i18n.locale)}
					>{formatRelative(item.finished_at, i18n.locale)}</time
				>
			{/if}
		</span>
		{#if reason}
			<span class="text-sm">{t(reason.key, reason.params)}</span>
		{/if}
		{#if item.detail && (item.state === 'failed' || item.reason === 'manager')}
			<span class="text-xs [overflow-wrap:anywhere] text-fg-muted">{item.detail}</span>
		{/if}
		{#if item.state === 'running' && item.progress !== null}
			<span class="grid max-w-md gap-1">
				<Progress value={item.progress / 100} label={title} />
				{#if item.eta || item.encoder}
					<span class="text-xs text-fg-muted">
						{[
							item.eta ? t('transcoding.active.eta', { eta: item.eta }) : null,
							item.encoder ? t('transcoding.active.encoder', { encoder: item.encoder }) : null
						]
							.filter(Boolean)
							.join(' · ')}
					</span>
				{/if}
			</span>
		{/if}
		{#if failed}
			<span class="text-sm text-danger" role="alert">{failed}</span>
		{/if}
	</span>
	{#if canConvert(item)}
		<button
			type="button"
			class={[button.smallSecondary, 'shrink-0']}
			title={t('transcoding.action.convert.hint')}
			disabled={busy}
			onclick={ask}
		>
			{item.state === 'failed' || item.state === 'skipped'
				? t('transcoding.action.retry')
				: t('transcoding.action.convert')}
		</button>
	{/if}
</li>
