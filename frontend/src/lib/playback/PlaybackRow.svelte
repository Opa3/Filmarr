<script lang="ts">
	import type { Playback } from '#lib/api/playback.ts';
	import { posterUrl } from '#lib/api/titles.ts';
	import Poster from '#lib/components/Poster.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { durationParts, formatDateTime, formatPercent, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { MessageKey } from '#lib/i18n/translate.ts';
	import Progress from '#lib/titles/Progress.svelte';
	import { resolve } from '$app/paths';
	import { deviceOf, episodeOf, headline, playbackWord, watchedSeconds } from './words.ts';

	/**
	 * One playback in a list: poster, what, who, when, how far, on which device. `live`: what runs
	 * now, with a bar of how far it is.
	 */
	let {
		playback,
		showPerson = true,
		live = false
	}: { playback: Playback; showPerson?: boolean; live?: boolean } = $props();

	const word = $derived(playbackWord(playback));
	const head = $derived(headline(playback));
	const episode = $derived(episodeOf(playback));
	const device = $derived(deviceOf(playback));
	const watched = $derived(live ? null : watchedSeconds(playback));
	const stoppedAt = $derived(
		playback.ended_at !== null && !playback.completed && playback.progress !== null
			? playback.progress
			: null
	);
	const methods: Record<string, MessageKey> = {
		DirectPlay: 'playback.method.DirectPlay',
		Remux: 'playback.method.Remux',
		DirectStream: 'playback.method.DirectStream',
		Transcode: 'playback.method.Transcode'
	};
	const method = $derived(playback.method ? methods[playback.method] : undefined);

	function duration(seconds: number): string {
		return durationParts(seconds)
			.map((part) => t(part.key, { count: part.count }))
			.join(' ');
	}
</script>

<li class="flex min-w-0 items-center gap-3 px-4 py-2.5">
	<span class="w-8 shrink-0">
		<Poster
			src={playback.title ? posterUrl(playback.title, 'small') : null}
			title={head}
			kind={playback.title?.kind ?? (playback.item_kind === 'episode' ? 'series' : 'movie')}
		/>
	</span>
	<span class="grid min-w-0 flex-1 gap-1">
		<span class="flex min-w-0 items-baseline gap-2">
			{#if playback.title}
				<a
					href={resolve('/titles/[id]', { id: String(playback.title.id) })}
					class="truncate font-semibold hover:underline">{head}</a
				>
			{:else}
				<span class="truncate font-semibold" title={t('playback.unmatched')}>{head}</span>
			{/if}
			{#if episode}<span class="text-xs whitespace-nowrap text-fg-muted">{episode}</span>{/if}
			{#if playback.item_kind === 'episode' && playback.name}
				<span class="truncate text-xs text-fg-muted">{playback.name}</span>
			{/if}
		</span>
		<span class="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
			<StatusBadge label={t(word.label)} tone={word.tone} />
			{#if showPerson}
				<!-- eslint-disable svelte/no-navigation-without-resolve -- resolved, plus a query -->
				<a
					href={`${resolve('/playback')}?user=${encodeURIComponent(playback.user_id)}`}
					class="font-semibold text-fg hover:underline"
					title={t('playback.people.show', { name: playback.user_name })}>{playback.user_name}</a
				>
				<!-- eslint-enable svelte/no-navigation-without-resolve -->
			{/if}
			<time
				datetime={playback.started_at}
				title={playback.start_known
					? formatDateTime(playback.started_at, i18n.locale)
					: `${formatDateTime(playback.started_at, i18n.locale)} · ${t('playback.lastState')}`}
				>{formatRelative(playback.started_at, i18n.locale)}</time
			>
			{#if watched !== null}
				<span>{t('playback.watched', { time: duration(watched) })}</span>
			{/if}
			{#if stoppedAt !== null}
				<span>{t('playback.at', { percent: formatPercent(stoppedAt, i18n.locale) })}</span>
			{/if}
			{#if device}<span class="[overflow-wrap:anywhere]">{device}</span>{/if}
			{#if method}<span>{t(method)}</span>{/if}
		</span>
		{#if live && playback.progress !== null}
			<Progress value={playback.progress} tone={word.tone} label={head} />
		{/if}
	</span>
</li>
