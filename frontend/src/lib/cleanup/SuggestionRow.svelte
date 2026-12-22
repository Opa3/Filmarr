<script lang="ts">
	import { dismissSuggestion, restoreSuggestion, type Suggestion } from '#lib/api/cleanup.ts';
	import { posterUrl } from '#lib/api/titles.ts';
	import Poster from '#lib/components/Poster.svelte';
	import { button } from '#lib/components/classes.ts';
	import { formatBytes, formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import { ExternalLink } from '@lucide/svelte';
	import DeleteSuggestion from './DeleteSuggestion.svelte';
	import { reason } from './words.ts';

	/**
	 * One suggestion: the film, series or season, why it is suggested, the room it frees, who
	 * asked for it; to pass it over (or suggest it again) and to delete it. What only Jellyfin
	 * has is deleted there.
	 */
	let { item, onchange }: { item: Suggestion; onchange: () => void } = $props();

	let busy = $state(false);
	let failed = $state(false);

	const name = $derived(
		item.title.year ? `${item.title.name} (${item.title.year})` : item.title.name
	);
	const why = $derived(reason(item, i18n.locale));

	async function act(action: (item: Suggestion) => Promise<void>): Promise<void> {
		busy = true;
		failed = false;
		try {
			await action(item);
			onchange();
		} catch {
			failed = true;
		} finally {
			busy = false;
		}
	}
</script>

<li class="flex min-w-0 items-start gap-3 px-4 py-3">
	<span class="w-10 shrink-0">
		<Poster src={posterUrl(item.title, 'small')} title={item.title.name} kind={item.title.kind} />
	</span>
	<span class="grid min-w-0 flex-1 gap-1.5">
		<span class="flex min-w-0 items-baseline gap-2">
			<a
				href={resolve('/titles/[id]', { id: String(item.title.id) })}
				class="truncate font-semibold hover:underline">{name}</a
			>
			{#if item.season_number !== null}
				<span class="text-xs whitespace-nowrap text-fg-muted"
					>{t('cleanup.season', { number: item.season_number })}</span
				>
			{/if}
		</span>
		<span class="text-sm">{t(why.key, why.params)}</span>
		<span class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
			{#if item.episodes !== null}
				<span>{t('cleanup.episodes', { count: item.episodes })}</span>
			{/if}
			{#if item.requested_by.length > 0}
				<span>{t('cleanup.requestedBy', { names: item.requested_by.join(', ') })}</span>
			{/if}
			{#if item.dismissed_at}
				<time datetime={item.dismissed_at} title={formatDateTime(item.dismissed_at, i18n.locale)}
					>{t('cleanup.passedAt', { when: formatRelative(item.dismissed_at, i18n.locale) })}</time
				>
			{/if}
		</span>
		<span class="flex flex-wrap items-center gap-2 pt-1">
			{#if item.dismissed_at}
				<button
					type="button"
					class={button.smallSecondary}
					disabled={busy}
					onclick={() => act(restoreSuggestion)}>{t('cleanup.restore')}</button
				>
			{:else}
				<button
					type="button"
					class={button.smallSecondary}
					title={t('cleanup.dismiss.hint')}
					disabled={busy}
					onclick={() => act(dismissSuggestion)}>{t('cleanup.dismiss')}</button
				>
			{/if}
			{#if !item.only_in_jellyfin}
				<DeleteSuggestion {item} ondeleted={onchange} />
			{:else if item.title.jellyfin_url}
				<a
					href={item.title.jellyfin_url}
					target="_blank"
					rel="external noreferrer"
					class={[button.smallQuiet, 'inline-flex items-center gap-1']}
				>
					{t('cleanup.openJellyfin')}
					<ExternalLink class="size-3.5" aria-hidden="true" />
				</a>
			{/if}
		</span>
		{#if item.only_in_jellyfin}
			<p class="text-xs text-fg-muted">
				{t('cleanup.onlyJellyfin', {
					service: item.title.kind === 'movie' ? 'Radarr' : 'Sonarr'
				})}
			</p>
		{/if}
		{#if failed}
			<p class="text-sm text-danger" role="alert">{t('cleanup.actionFailed')}</p>
		{/if}
	</span>
	<span class="shrink-0 text-right text-sm font-semibold whitespace-nowrap tabular-nums">
		{#if item.size_bytes !== null}
			{formatBytes(item.size_bytes, i18n.locale)}
		{:else}
			<span class="font-normal text-fg-muted">{t('cleanup.sizeUnknown')}</span>
		{/if}
	</span>
</li>
