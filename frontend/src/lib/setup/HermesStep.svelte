<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import {
		getHermesStatus,
		type HermesReportSettings,
		type HermesSettings,
		type HermesStatus
	} from '#lib/api/hermes.ts';
	import { getSection } from '#lib/api/settings.ts';
	import { button } from '#lib/components/classes.ts';
	import HermesAccess from '#lib/hermes/HermesAccess.svelte';
	import HermesReporting from '#lib/hermes/HermesReporting.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { onMount } from 'svelte';

	/** A step of the assistant about Hermes, with the same parts as Einstellungen → Hermes. */
	let { part }: { part: 'access' | 'reports' } = $props();

	let settings = $state<HermesSettings | null>(null);
	let reports = $state<HermesReportSettings | null>(null);
	let status = $state<HermesStatus | null>(null);
	let error = $state<ApiError | null>(null);

	async function load(): Promise<void> {
		error = null;
		try {
			[settings, reports, status] = await Promise.all([
				getSection<HermesSettings>('hermes'),
				getSection<HermesReportSettings>('hermes_reports'),
				getHermesStatus()
			]);
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	onMount(load);
</script>

{#if error}
	<div
		class="grid justify-items-start gap-3 rounded-lg border border-border bg-surface-raised px-4 py-4"
		role="alert"
	>
		<p class="text-danger">
			{error.status === null ? t('error.network') : t('error.http', { status: error.status })}
		</p>
		<button type="button" onclick={load} class={button.primary}>{t('common.retry')}</button>
	</div>
{:else if !settings || !reports || !status}
	<p class="text-fg-muted">{t('common.loading')}</p>
{:else if part === 'access'}
	<HermesAccess bind:settings bind:status />
{:else}
	<HermesReporting bind:reports />
{/if}
