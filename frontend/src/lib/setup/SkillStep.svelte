<script lang="ts">
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import CopyField from '#lib/components/CopyField.svelte';
	import CodeBlock from '#lib/hermes/CodeBlock.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { Download } from '@lucide/svelte';
	import { onMount } from 'svelte';
	import { SKILL_PATH, skill } from './skill.ts';

	/** The skill for Hermes: to download, where it goes, and how Hermes learns it. */
	let file = $state('');

	onMount(() => {
		file = URL.createObjectURL(new Blob([skill.text], { type: 'text/markdown' }));
		return () => URL.revokeObjectURL(file);
	});
</script>

<Card
	title={skill.version
		? t('setup.skill.file', { version: skill.version })
		: t('setup.skill.fileUnknown')}
	text={t('setup.skill.fileText')}
>
	<div class="grid gap-2">
		<h3 class="text-sm font-semibold">{t('setup.skill.steps')}</h3>
		<ol class="grid list-decimal gap-1.5 ps-5 text-sm">
			<li>{t('setup.skill.step.1')}</li>
			<li>{t('setup.skill.step.2')}</li>
			<li>{t('setup.skill.step.3')}</li>
		</ol>
	</div>

	<div>
		<!-- eslint-disable svelte/no-navigation-without-resolve -- a file made in the page -->
		<a
			href={file || undefined}
			download="SKILL.md"
			class={[button.primary, 'inline-flex items-center gap-2']}
		>
			<Download class="size-4" aria-hidden="true" />
			{t('setup.skill.download')}
		</a>
		<!-- eslint-enable svelte/no-navigation-without-resolve -->
	</div>

	<CopyField label={t('setup.skill.path')} value={SKILL_PATH} />

	<details class="rounded-md border border-border">
		<summary class="cursor-pointer px-3 py-2 text-sm font-medium">
			{t('setup.skill.content')}
		</summary>
		<div class="border-t border-border px-3 py-3">
			<CodeBlock label={t('setup.skill.contentLabel')} text={skill.text} />
		</div>
	</details>
</Card>
