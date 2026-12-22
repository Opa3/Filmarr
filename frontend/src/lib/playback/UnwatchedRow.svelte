<script lang="ts">
	import { posterUrl } from '#lib/api/titles.ts';
	import type { UnwatchedEntry } from '#lib/api/unwatched.ts';
	import Poster from '#lib/components/Poster.svelte';
	import { formatBytes, formatDate, formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';

	/**
	 * One film, series or season in "Nicht mehr angeschaut": how much room it takes, when it was
	 * watched last and by whom, when it came, who asked for it.
	 */
	let { entry }: { entry: UnwatchedEntry } = $props();

	const name = $derived(
		entry.title.year ? `${entry.title.name} (${entry.title.year})` : entry.title.name
	);

	const watched = $derived.by(() => {
		if (!entry.watched) {
			return t(entry.in_jellyfin ? 'unwatched.neverWatched' : 'unwatched.notInJellyfin');
		}
		const who = entry.last_watched_by;
		if (entry.last_watched_at === null) {
			return who ? t('unwatched.watchedUnknownBy', { name: who }) : t('unwatched.watchedUnknown');
		}
		const when = formatRelative(entry.last_watched_at, i18n.locale);
		return who
			? t('unwatched.lastWatchedBy', { when, name: who })
			: t('unwatched.lastWatched', { when });
	});
</script>

<li class="flex min-w-0 items-center gap-3 px-4 py-2.5">
	<span class="w-8 shrink-0">
		<Poster
			src={posterUrl(entry.title, 'small')}
			title={entry.title.name}
			kind={entry.title.kind}
		/>
	</span>
	<span class="grid min-w-0 flex-1 gap-1">
		<span class="flex min-w-0 items-baseline gap-2">
			<a
				href={resolve('/titles/[id]', { id: String(entry.title.id) })}
				class="truncate font-semibold hover:underline">{name}</a
			>
			{#if entry.season_number !== null}
				<span class="text-xs whitespace-nowrap text-fg-muted"
					>{t('unwatched.season', { number: entry.season_number })}</span
				>
			{/if}
		</span>
		<span class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
			{#if entry.watched && entry.last_watched_at}
				<time
					datetime={entry.last_watched_at}
					title={formatDateTime(entry.last_watched_at, i18n.locale)}>{watched}</time
				>
			{:else}
				<span class={entry.watched ? undefined : 'font-semibold text-fg'}>{watched}</span>
			{/if}
			{#if entry.added_at}
				<time datetime={entry.added_at} title={formatDate(entry.added_at, i18n.locale)}
					>{t('unwatched.addedAt', { when: formatRelative(entry.added_at, i18n.locale) })}</time
				>
			{/if}
			{#if entry.episodes !== null}
				<span>{t('unwatched.episodes', { count: entry.episodes })}</span>
			{/if}
			{#if entry.only_in_jellyfin}
				<span>{t('unwatched.onlyJellyfin')}</span>
			{/if}
			{#if entry.requested_by.length > 0}
				<span>{t('unwatched.requestedBy', { names: entry.requested_by.join(', ') })}</span>
			{/if}
		</span>
	</span>
	<span class="shrink-0 text-right text-sm font-semibold whitespace-nowrap tabular-nums">
		{#if entry.size_bytes !== null}
			{formatBytes(entry.size_bytes, i18n.locale)}
		{:else}
			<span class="font-normal text-fg-muted">{t('unwatched.sizeUnknown')}</span>
		{/if}
	</span>
</li>
