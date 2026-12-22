<script lang="ts">
	import type { ServiceStatus } from '#lib/api/services.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { CircleAlert, CircleCheck } from '@lucide/svelte';

	/**
	 * What "Verbindung testen" found: whether the service answers, as what it names itself and
	 * in which version, and what it said if not.
	 */
	let { status }: { status: ServiceStatus } = $props();
</script>

<div
	role={status.ok ? 'status' : 'alert'}
	class={[
		'flex gap-2 rounded-md border px-3 py-2 text-sm',
		status.ok ? 'border-ok text-ok' : 'border-danger text-danger'
	]}
>
	{#if status.ok}
		<CircleCheck class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
	{:else}
		<CircleAlert class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
	{/if}
	<div class="grid min-w-0 gap-0.5">
		<p class="font-medium">
			{status.ok ? t('settings.test.ok') : t('settings.test.failed')}
			{#if status.instance_name || status.version}
				<span class="font-normal text-fg-muted">
					{#if status.instance_name}· {status.instance_name}{/if}
					{#if status.version}· {t('settings.test.version', { version: status.version })}{/if}
				</span>
			{/if}
		</p>
		{#if status.message}
			<p class="[overflow-wrap:anywhere] text-fg">{status.message}</p>
		{/if}
	</div>
</div>
