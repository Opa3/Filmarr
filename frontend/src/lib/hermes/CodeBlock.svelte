<script lang="ts">
	import { button } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';

	/**
	 * Lines to copy into a file of another program, as they are: the line breaks and the
	 * indentation matter (`CopyField` is for one value on one line).
	 */
	let { label, text }: { label: string; text: string } = $props();

	let copied = $state(false);
	const id = $props.id();

	async function copy(): Promise<void> {
		try {
			await navigator.clipboard.writeText(text);
			copied = true;
			setTimeout(() => (copied = false), 2_000);
		} catch {
			// No clipboard (plain http, an old browser): the text is selectable by hand.
		}
	}
</script>

<div class="grid gap-1">
	<span {id} class="text-sm font-medium">{label}</span>
	<pre
		aria-labelledby={id}
		class="overflow-x-auto rounded-md bg-surface-sunken px-3 py-2 font-mono text-xs leading-relaxed select-all">{text}</pre>
	<div>
		<button type="button" onclick={copy} class={button.secondary}>
			<span aria-live="polite">{copied ? t('common.copied') : t('common.copy')}</span>
		</button>
	</div>
</div>
