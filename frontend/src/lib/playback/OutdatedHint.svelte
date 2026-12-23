<script lang="ts">
	import { formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { resolve } from '$app/paths';

	// Why "not watched" may be wrong here: Filmarr is not reading what gets watched.
	let { outdated, readAt }: { outdated: 'off' | 'stale' | null; readAt: string | null } = $props();

	const text = $derived(
		outdated === 'off'
			? t('playback.outdated.off')
			: readAt
				? t('playback.outdated.stale', { time: formatRelative(readAt, i18n.locale) })
				: t('playback.outdated.never')
	);
</script>

{#if outdated}
	<p class="text-sm text-warn" role="status">
		{text}
		<a href={resolve('/settings/playback')} class="underline hover:no-underline"
			>{t('playback.outdated.settings')}</a
		>
	</p>
{/if}
