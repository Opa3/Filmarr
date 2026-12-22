<script lang="ts">
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';

	/**
	 * A field for a secret (API key, password, token). The stored value never reaches the
	 * browser: the field only says whether one is stored. Typing sets a new one, leaving it
	 * empty keeps the stored one, "Entfernen" removes it with the next save.
	 */
	let {
		id,
		label,
		help,
		isSet,
		value = $bindable(''),
		removed = $bindable(false),
		error
	}: {
		id: string;
		label: string;
		help?: string;
		/** Whether a value is stored. */
		isSet: boolean;
		value?: string;
		removed?: boolean;
		error?: string;
	} = $props();
</script>

<div class="grid gap-1">
	<div class="flex flex-wrap items-center gap-2">
		<label for={id} class="text-sm font-medium">{label}</label>
		<span
			class={[
				'rounded-full px-2 py-0.5 text-xs',
				isSet && !removed ? 'bg-accent-soft text-fg' : 'bg-surface-sunken text-fg-muted'
			]}
		>
			{isSet ? t('settings.secret.set') : t('settings.secret.notSet')}
		</span>
	</div>
	<div class="flex flex-wrap gap-2">
		<input
			{id}
			type="password"
			bind:value
			disabled={removed}
			autocomplete="new-password"
			spellcheck="false"
			placeholder={isSet ? t('settings.secret.keep') : ''}
			aria-invalid={error ? 'true' : undefined}
			aria-describedby={`${id}-hint`}
			class={[
				input,
				'min-w-0 flex-1 font-mono placeholder:font-sans disabled:opacity-50',
				error && 'border-danger'
			]}
		/>
		{#if isSet}
			<button
				type="button"
				onclick={() => {
					removed = !removed;
					if (removed) value = '';
				}}
				class={button.secondary}
			>
				{removed ? t('settings.secret.keepStored') : t('settings.secret.remove')}
			</button>
		{/if}
	</div>
	<div id={`${id}-hint`} class="grid gap-0.5 text-sm">
		{#if removed}
			<p class="text-warn">{t('settings.secret.willRemove')}</p>
		{/if}
		{#if error}
			<p class="text-danger">{error}</p>
		{/if}
		{#if help}
			<p class="text-fg-muted">{help}</p>
		{/if}
	</div>
</div>
