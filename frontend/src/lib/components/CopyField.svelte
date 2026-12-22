<script lang="ts">
	import { t } from '#lib/i18n/index.svelte.ts';
	import { button } from './classes.ts';

	/**
	 * A value to copy somewhere else (an address for Keycloak, a new API key): shown in full,
	 * with a button that puts it on the clipboard.
	 */
	let { label, value }: { label: string; value: string } = $props();

	let copied = $state(false);
	const id = $props.id();

	async function copy(): Promise<void> {
		try {
			await navigator.clipboard.writeText(value);
			copied = true;
			setTimeout(() => (copied = false), 2_000);
		} catch {
			// No clipboard (plain http, an old browser): the value is selectable by hand.
		}
	}
</script>

<div class="grid gap-1">
	<span {id} class="text-sm font-medium">{label}</span>
	<div class="flex flex-wrap items-center gap-2">
		<code
			aria-labelledby={id}
			class="min-w-0 flex-1 rounded-md bg-surface-sunken px-3 py-1.5 font-mono text-sm [overflow-wrap:anywhere] select-all"
			>{value}</code
		>
		<button type="button" onclick={copy} class={button.secondary}>
			<span aria-live="polite">{copied ? t('common.copied') : t('common.copy')}</span>
		</button>
	</div>
</div>
