<script lang="ts">
	import Card from '#lib/components/Card.svelte';
	import { t, type MessageKey } from '#lib/i18n/index.svelte.ts';

	/** How the webhook plugin of Jellyfin is set up (docs/jellyfin.md). Filmarr works without. */
	const steps: MessageKey[] = [
		'setup.jellyfin.plugin.1',
		'setup.jellyfin.plugin.2',
		'setup.jellyfin.plugin.3',
		'setup.jellyfin.plugin.4',
		'setup.jellyfin.plugin.5'
	];
</script>

<Card title={t('setup.jellyfin.plugin.title')} text={t('setup.jellyfin.plugin.text')}>
	<ol class="grid list-decimal gap-1.5 ps-5 text-sm">
		{#each steps as step (step)}
			<li>{t(step)}</li>
		{/each}
	</ol>
</Card>
