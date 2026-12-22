<script lang="ts">
	import { groups, type Channel, type Group } from '#lib/api/notifications.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import { updateSection } from '#lib/api/settings.ts';
	import Card from '#lib/components/Card.svelte';
	import { button } from '#lib/components/classes.ts';
	import DataTable from '#lib/components/DataTable.svelte';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { untrack } from 'svelte';
	import {
		changedRules,
		channelLabel,
		groupHint,
		groupLabel,
		rulesOf,
		toggled,
		type Rules
	} from './rules.ts';

	/**
	 * Which channel reports which group: a row per group, a column per channel. Saved per
	 * channel in its settings section (`groups`). `onsaved` lets the page load the channels again.
	 */
	let { channels, onsaved }: { channels: readonly Channel[]; onsaved?: () => void } = $props();

	const saved = $derived(rulesOf(channels));
	/** Only the channels changed here and not saved yet. */
	let edits = $state<Rules>({});
	const current = $derived({ ...saved, ...edits });
	const changed = $derived(changedRules(saved, current));

	let saving = $state(false);
	let justSaved = $state(false);
	let problem = $state<string | null>(null);

	// A change counts as saved once the channels come back with it (after `onsaved`).
	$effect(() => {
		const fresh = saved;
		untrack(() => {
			const open = changedRules(fresh, { ...fresh, ...edits });
			if (open.length !== Object.keys(edits).length) edits = Object.fromEntries(open);
		});
	});

	function toggle(channel: string, group: Group): void {
		const next = toggled(current, channel, group);
		edits = { ...edits, [channel]: next[channel] };
		justSaved = false;
	}

	function name(channel: Channel): string {
		const key = channelLabel(channel.name);
		return key ? t(key) : channel.name;
	}

	async function save(): Promise<void> {
		if (changed.length === 0 || saving) return;
		saving = true;
		problem = null;
		try {
			for (const [channel, chosen] of changed) {
				await updateSection(channel, { groups: chosen });
			}
			justSaved = true;
		} catch (cause) {
			problem = problemOf(cause).message ?? t('error.network');
		} finally {
			saving = false;
			onsaved?.();
		}
	}
</script>

<Card
	id="notifications-rules"
	title={t('notifications.rules.title')}
	text={t('notifications.rules.text')}
>
	<!-- Wide screens: a row per group, a column per channel. -->
	<div class="hidden min-w-0 sm:block">
		<DataTable label={t('notifications.rules.title')}>
			{#snippet head()}
				<th scope="col">{t('notifications.rules.group')}</th>
				{#each channels as channel (channel.name)}
					<th scope="col" class="text-center">
						<span class={channel.enabled ? '' : 'text-fg-faint'}>{name(channel)}</span>
						{#if !channel.enabled}
							<span class="block text-xs font-normal text-fg-faint">
								{t('notifications.rules.off')}
							</span>
						{/if}
					</th>
				{/each}
			{/snippet}
			{#each groups as group (group)}
				<tr>
					<th scope="row" class="min-w-40 text-left font-normal">
						<span class="block font-medium text-fg">{t(groupLabel[group])}</span>
						<span class="block text-xs text-fg-muted">{t(groupHint[group])}</span>
					</th>
					{#each channels as channel (channel.name)}
						<td class="text-center">
							<input
								type="checkbox"
								checked={current[channel.name]?.includes(group) ?? false}
								onchange={() => toggle(channel.name, group)}
								aria-label={t('notifications.rules.choose', {
									group: t(groupLabel[group]),
									channel: name(channel)
								})}
							/>
						</td>
					{/each}
				</tr>
			{/each}
		</DataTable>
	</div>

	<!-- Phones: five columns do not fit, so every channel lists its groups. -->
	<div class="grid grid-cols-[minmax(0,1fr)] gap-3 sm:hidden">
		{#each channels as channel (channel.name)}
			<fieldset class="grid grid-cols-2 gap-x-3 gap-y-2 rounded-lg border border-border px-3 py-2">
				<legend class="px-1 text-sm font-semibold">
					{name(channel)}
					{#if !channel.enabled}
						<span class="font-normal text-fg-faint">· {t('notifications.rules.off')}</span>
					{/if}
				</legend>
				{#each groups as group (group)}
					<label class="flex items-start gap-2 text-sm">
						<input
							type="checkbox"
							class="mt-0.5"
							checked={current[channel.name]?.includes(group) ?? false}
							onchange={() => toggle(channel.name, group)}
						/>
						<span>{t(groupLabel[group])}</span>
					</label>
				{/each}
			</fieldset>
		{/each}
	</div>

	<div class="flex flex-wrap items-center gap-2">
		<button
			type="button"
			onclick={save}
			disabled={changed.length === 0 || saving}
			class={button.primary}
		>
			{saving ? t('settings.saving') : t('settings.save')}
		</button>
		{#if changed.length > 0}
			<button type="button" onclick={() => (edits = {})} class={button.quiet}>
				{t('settings.discard')}
			</button>
		{/if}
		<p class="text-sm" aria-live="polite">
			{#if problem}
				<span class="text-danger">{problem}</span>
			{:else if changed.length > 0}
				<span class="text-warn">{t('settings.unsaved')}</span>
			{:else if justSaved}
				<span class="text-ok">{t('settings.saved')}</span>
			{/if}
		</p>
	</div>
</Card>
