<script lang="ts">
	import type { Title } from '#lib/api/titles.ts';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { titleBadge } from './status.ts';

	/** The state of a title in one word with its dot: its problem if it is stuck. */
	let { title }: { title: Pick<Title, 'status' | 'problem'> } = $props();

	const badge = $derived(titleBadge(title));
</script>

<StatusBadge label={t(badge.label)} tone={badge.tone} />
