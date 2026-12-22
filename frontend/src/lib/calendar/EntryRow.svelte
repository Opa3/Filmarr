<script lang="ts">
	import type { CalendarEntry } from '#lib/api/calendar.ts';
	import Poster from '#lib/components/Poster.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import Progress from '#lib/titles/Progress.svelte';
	import { kindLabel } from '#lib/titles/status.ts';
	import { resolve } from '$app/paths';
	import { ExternalLink } from '@lucide/svelte';
	import { airTime, entryBadge, episodesCode, partlyThere, releaseLabel } from './calendar.ts';

	/** An entry of the list: poster, name, which release or episodes, state, and the way on. */
	let { entry }: { entry: CalendarEntry } = $props();

	const badge = $derived(entryBadge(entry));
	const meta = $derived([entry.year, t(kindLabel[entry.kind])].filter(Boolean).join(' · '));
	const detail = $derived.by(() => {
		if (entry.kind !== 'series') return entry.release ? t(releaseLabel[entry.release]) : '';
		const parts = [episodesCode(entry)];
		const only = entry.episodes.length === 1 ? entry.episodes[0].name : null;
		if (only) parts.push(t('calendar.episodeName', { name: only }));
		const time = airTime(entry, i18n.locale);
		if (time) parts.push(time);
		return parts.join(' · ');
	});
	const partly = $derived(partlyThere(entry));
</script>

<li class="flex min-w-0 items-center gap-3 px-3 py-2.5">
	<span class="w-10 shrink-0">
		<Poster
			src={entry.poster ? `${entry.poster}?size=small` : null}
			title={entry.name}
			kind={entry.kind}
		/>
	</span>
	<span class="grid min-w-0 flex-1 gap-1">
		<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
			{#if entry.title_id !== null}
				<a
					href={resolve('/titles/[id]', { id: String(entry.title_id) })}
					class="font-semibold [overflow-wrap:anywhere] hover:underline">{entry.name}</a
				>
			{:else}
				<span class="font-semibold [overflow-wrap:anywhere]">{entry.name}</span>
			{/if}
			<span class="text-xs text-fg-muted">{meta}</span>
		</span>
		{#if detail}
			<span class="text-xs [overflow-wrap:anywhere] text-fg-muted">{detail}</span>
		{/if}
		<span class="flex flex-wrap items-center gap-x-3 gap-y-1">
			<StatusBadge label={t(badge.label)} tone={badge.tone} />
			{#if partly !== null}
				<span class="text-xs whitespace-nowrap text-fg-muted"
					>{t('calendar.partly', { there: partly, count: entry.episodes.length })}</span
				>
			{/if}
			{#if entry.state === 'loading' && entry.progress !== null && entry.problem !== 'download_failed'}
				<span class="w-40 max-w-full"><Progress value={entry.progress} label={entry.name} /></span>
			{/if}
			{#if entry.jellyfin_url}
				<a
					href={entry.jellyfin_url}
					target="_blank"
					rel="external noreferrer"
					class="inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg"
				>
					{t('calendar.jellyfin')}
					<ExternalLink class="size-3" aria-hidden="true" />
				</a>
			{/if}
		</span>
	</span>
</li>
