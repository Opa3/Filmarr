<script lang="ts">
	import type { BazarrConnection, SubtitleGap } from '#lib/api/subtitles.ts';
	import { posterUrl } from '#lib/api/titles.ts';
	import Poster from '#lib/components/Poster.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';
	import GapBody from './GapBody.svelte';

	/** One film or series of the page "Untertitel": poster and name, then what it misses. */
	let {
		gap,
		bazarr,
		onchange
	}: {
		gap: SubtitleGap;
		bazarr: BazarrConnection | null;
		onchange: () => void;
	} = $props();

	const name = $derived(
		gap.title?.year ? `${gap.title.name} (${gap.title.year})` : (gap.title?.name ?? gap.name)
	);
</script>

<li class="px-4 py-3">
	<GapBody {gap} {bazarr} {onchange}>
		{#snippet poster()}
			<span class="w-10 shrink-0">
				<Poster
					src={gap.title ? posterUrl(gap.title, 'small') : null}
					title={gap.title?.name ?? gap.name}
					kind={gap.kind}
				/>
			</span>
		{/snippet}
		{#snippet head()}
			<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
				{#if gap.title}
					<a
						href={resolve('/titles/[id]', { id: String(gap.title.id) })}
						class="truncate font-semibold hover:underline">{name}</a
					>
				{:else}
					<span class="truncate font-semibold">{name}</span>
				{/if}
				<span class="text-xs text-fg-muted">{t(`subtitles.kindLabel.${gap.kind}`)}</span>
			</span>
		{/snippet}
	</GapBody>
</li>
