<script lang="ts">
	import type { Person } from '#lib/api/playback.ts';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';

	/**
	 * The accounts of Jellyfin side by side: who watched last, how much lately, who watches now.
	 * A click shows only that person's playbacks; a second click everyone's again.
	 */
	let {
		people,
		selected,
		onselect
	}: {
		people: readonly Person[];
		/** The id of the account shown; empty: everyone. */
		selected: string;
		onselect: (userId: string) => void;
	} = $props();
</script>

<ul
	class="grid grid-cols-[repeat(auto-fill,minmax(min(12rem,calc(50%-0.375rem)),1fr))] gap-3"
	aria-label={t('playback.people.title')}
>
	{#each people as person (person.user_id)}
		<li class="min-w-0">
			<button
				type="button"
				aria-pressed={selected === person.user_id}
				onclick={() => onselect(selected === person.user_id ? '' : person.user_id)}
				class="grid w-full min-w-0 gap-1 rounded-lg border border-border bg-surface-raised px-4 py-3 text-left hover:bg-surface-hover aria-pressed:border-accent"
			>
				<span class="flex min-w-0 items-center gap-2">
					{#if person.watching > 0}
						<span class="size-2 shrink-0 rounded-full bg-info" aria-hidden="true"></span>
					{/if}
					<span class="truncate font-semibold">{person.name}</span>
					{#if person.is_admin}
						<span class="text-xs text-fg-muted">{t('playback.people.admin')}</span>
					{/if}
				</span>
				<span class="truncate text-xs text-fg-muted">
					{#if person.watching > 0}
						<span class="text-info">{t('playback.people.watching')}</span>
					{:else if person.last_played_at}
						<time
							datetime={person.last_played_at}
							title={formatDateTime(person.last_played_at, i18n.locale)}
							>{t('playback.people.last', {
								when: formatRelative(person.last_played_at, i18n.locale)
							})}</time
						>
					{:else}
						{t('playback.people.never')}
					{/if}
				</span>
				<span class="truncate text-xs text-fg-muted">
					{#if person.gone}
						{t('playback.people.gone')}
					{:else if person.is_disabled}
						{t('playback.people.disabled')}
					{:else}
						{t('playback.people.recent', { count: person.recent_plays })}
					{/if}
				</span>
			</button>
		</li>
	{/each}
</ul>
