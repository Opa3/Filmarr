<script lang="ts">
	import { posterUrl, type Title } from '#lib/api/titles.ts';
	import Poster from '#lib/components/Poster.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import Progress from './Progress.svelte';
	import TitleBadge from './TitleBadge.svelte';
	import { kindLabel } from './status.ts';

	/** A title as a tile: poster, name, year and kind, its state, and how far it loads. */
	let { title }: { title: Title } = $props();

	const meta = $derived([title.year, t(kindLabel[title.kind])].filter(Boolean).join(' · '));
</script>

<a
	href={resolve('/titles/[id]', { id: String(title.id) })}
	class="group grid min-w-0 content-start gap-2 rounded-lg focus-visible:outline-2 focus-visible:outline-offset-4"
>
	<div class="transition-opacity group-hover:opacity-90">
		<Poster src={posterUrl(title, 'medium')} title={title.name} kind={title.kind} />
	</div>
	<div class="grid min-w-0 gap-1">
		<span class="line-clamp-2 leading-snug font-semibold group-hover:underline">{title.name}</span>
		<span class="text-xs text-fg-muted">
			{meta}
		</span>
		<span class="flex flex-wrap items-center gap-x-2 gap-y-1">
			<TitleBadge {title} />
			{#if title.episodes && title.episodes.episodes > 0}
				<span class="text-xs whitespace-nowrap text-fg-muted"
					>{t('titles.episodes', {
						files: title.episodes.files,
						episodes: title.episodes.episodes
					})}</span
				>
			{/if}
		</span>
		{#if title.progress !== null && title.status === 'downloading' && title.problem !== 'download_failed'}
			<Progress value={title.progress} label={title.name} />
		{/if}
	</div>
</a>
