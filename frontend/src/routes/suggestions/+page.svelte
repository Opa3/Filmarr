<script lang="ts">
	import { getAiTask, taskDone } from '#lib/api/ai.ts';
	import { getSection } from '#lib/api/settings.ts';
	import { getPeople, type Person } from '#lib/api/people.ts';
	import { listPeople as listAccounts, type Person as Account } from '#lib/api/playback.ts';
	import { problemOf } from '#lib/api/problems.ts';
	import {
		askSuggestions,
		MAX_WISH,
		requestSuggested,
		type Kind,
		type Scope,
		type Suggestion,
		type SuggestionRun,
		type SuggestionTask
	} from '#lib/api/suggestions.ts';
	import Card from '#lib/components/Card.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Poster from '#lib/components/Poster.svelte';
	import RowList from '#lib/components/RowList.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { button, input } from '#lib/components/classes.ts';
	import { t } from '#lib/i18n/index.svelte.ts';
	import { kindLabel } from '#lib/titles/status.ts';
	import { resolve } from '$app/paths';
	import { Sparkles } from '@lucide/svelte';

	/**
	 * "Vorschläge" (FP-23.1, docs/ki.md): what the household could watch next. The model sees
	 * what the people watched (per person or all together) and a sentence of the person at the
	 * keyboard; Filmarr checks what it names against Seerr or the library and shows what is left.
	 * Requesting is one click, the way every request goes: through Seerr.
	 */
	const POLL = 2000;
	const REMEMBER = 'filmarr.suggestions.task';

	let enabled = $state<boolean | null>(null);
	/** The accounts of Jellyfin: the history is theirs, so they are who one picks. */
	let accounts = $state<Account[]>([]);
	/** The people of Einstellungen → Personen, only to call an account by the person's name. */
	let people = $state<Person[]>([]);
	let scope = $state<Scope>('new');
	/** Whose taste: the id of an account in Jellyfin; `null`: everyone's. */
	let userId = $state<string | null>(null);
	let kind = $state<Kind | null>(null);
	let wish = $state('');
	let task = $state<SuggestionTask | null>(null);
	let failure = $state<string | null>(null);
	/** What happened to the request of each suggestion, by its number at TMDB. */
	let requests = $state<Record<number, { state: 'busy' | 'done' | 'failed'; text: string }>>({});

	const running = $derived(task !== null && !taskDone(task));
	const run = $derived<SuggestionRun | null>(task?.ok ? task.value : null);
	/** Who the shown result was made for: a request goes out in their name. */
	const madeFor = $derived(run?.person_id ?? null);
	/** The accounts to pick from, called by the name of the person who owns them, if any. */
	const choices = $derived(
		accounts
			.filter((account) => !account.gone && !account.is_disabled)
			.map((account) => {
				const owner = people.find((person) =>
					person.accounts.some(
						(own) =>
							own.kind === 'jellyfin' && own.key.toLowerCase() === account.user_id.toLowerCase()
					)
				);
				const name =
					owner && owner.name !== account.name ? `${owner.name} (${account.name})` : account.name;
				return {
					id: account.user_id,
					label: account.plays > 0 ? name : `${name} · ${t('suggestions.person.nothing')}`
				};
			})
			.sort((left, right) => left.label.localeCompare(right.label))
	);

	$effect(() => {
		void (async () => {
			try {
				enabled = (await getSection<{ enabled?: boolean }>('suggestions')).enabled === true;
			} catch {
				enabled ??= false;
			}
			if (enabled) {
				// Each on its own: the list works without the people, and the other way round.
				const [found, named] = await Promise.allSettled([listAccounts(), getPeople()]);
				if (found.status === 'fulfilled') accounts = found.value;
				if (named.status === 'fulfilled') people = named.value.people;
			}
			const remembered = Number(sessionStorage.getItem(REMEMBER));
			if (remembered > 0) await follow(remembered);
		})();
	});

	/** Look at a task until it is over; only the newest one counts. */
	let following = 0;
	async function follow(id: number): Promise<void> {
		const ticket = ++following;
		for (;;) {
			let next: SuggestionTask;
			try {
				next = await getAiTask<SuggestionRun>(id);
			} catch {
				if (ticket === following) sessionStorage.removeItem(REMEMBER);
				return;
			}
			if (ticket !== following) return;
			task = next;
			if (taskDone(next)) return;
			await new Promise((done) => setTimeout(done, POLL));
			if (ticket !== following) return;
		}
	}

	$effect(() => {
		return () => {
			following++;
		};
	});

	async function ask(): Promise<void> {
		failure = null;
		requests = {};
		try {
			const queued = await askSuggestions({
				scope,
				person_id: null,
				user_id: userId,
				kind,
				wish: wish.trim()
			});
			task = queued;
			sessionStorage.setItem(REMEMBER, String(queued.id));
			await follow(queued.id);
		} catch (cause) {
			failure = problemOf(cause).message ?? t('suggestions.failed');
		}
	}

	async function request(item: Suggestion): Promise<void> {
		if (item.tmdb_id === null) return;
		const key = item.tmdb_id;
		requests[key] = { state: 'busy', text: '' };
		try {
			const done = await requestSuggested(item.kind, key, madeFor);
			const text =
				done.result === 'requested'
					? done.waiting
						? t('suggestions.request.waiting', { reason: done.waiting })
						: t('suggestions.request.done')
					: t(`suggestions.request.${done.result}`);
			requests[key] = { state: 'done', text };
		} catch (cause) {
			requests[key] = {
				state: 'failed',
				text: problemOf(cause).message ?? t('suggestions.failed')
			};
		}
	}

	function posterOf(item: Suggestion): string | null {
		return item.title_id === null ? null : `/api/v1/titles/${item.title_id}/poster?size=medium`;
	}

	const scopes = $derived([
		{ value: 'new' as const, label: t('suggestions.scope.new') },
		{ value: 'library' as const, label: t('suggestions.scope.library') }
	]);
	const kinds = $derived([
		{ value: 'any' as const, label: t('suggestions.kind.any') },
		{ value: 'movie' as const, label: t('suggestions.kind.movie') },
		{ value: 'series' as const, label: t('suggestions.kind.series') }
	]);
</script>

<PageHeader title={t('suggestions.title')} note={t('suggestions.note')} />

{#if enabled === false}
	<EmptyState icon={Sparkles} title={t('suggestions.off.title')} text={t('suggestions.off.text')}>
		<a href={resolve('/settings/ai')} class={button.secondary}>{t('suggestions.off.link')}</a>
	</EmptyState>
{:else if enabled}
	<div class="grid gap-6">
		<Card title={t('suggestions.form.title')} text={t('suggestions.form.text')}>
			<form
				class="grid gap-4"
				onsubmit={(event) => {
					event.preventDefault();
					void ask();
				}}
			>
				<div class="grid gap-4 sm:grid-cols-2">
					<Segmented
						label={t('suggestions.scope')}
						value={scope}
						options={scopes}
						disabled={running}
						onchange={(value) => (scope = value)}
					/>
					<Segmented
						label={t('suggestions.kind')}
						value={kind ?? 'any'}
						options={kinds}
						disabled={running}
						onchange={(value) => (kind = value === 'any' ? null : value)}
					/>
				</div>
				<label class="grid gap-1.5 sm:max-w-xs">
					<span class="text-xs font-semibold text-fg-muted">{t('suggestions.person')}</span>
					<select
						class={input}
						disabled={running}
						value={userId ?? ''}
						onchange={(event) => (userId = event.currentTarget.value || null)}
					>
						<option value="">{t('suggestions.person.all')}</option>
						{#each choices as account (account.id)}
							<option value={account.id}>{account.label}</option>
						{/each}
					</select>
					{#if choices.length === 0}
						<span class="text-xs text-fg-faint">{t('suggestions.person.none')}</span>
					{/if}
				</label>
				<label class="grid gap-1.5">
					<span class="text-xs font-semibold text-fg-muted">{t('suggestions.wish')}</span>
					<textarea
						class={input}
						rows="2"
						maxlength={MAX_WISH}
						placeholder={t('suggestions.wish.placeholder')}
						disabled={running}
						bind:value={wish}></textarea>
					<span class="text-xs text-fg-faint">{t('suggestions.wish.hint')}</span>
				</label>
				<div class="flex flex-wrap items-center gap-3">
					<button type="submit" class={button.primary} disabled={running}>
						{running ? t('suggestions.asking') : t('suggestions.ask')}
					</button>
					{#if running}
						<span class="text-sm text-fg-muted" role="status">{t('suggestions.asking.text')}</span>
					{/if}
				</div>
				{#if failure}
					<p class="text-sm text-danger" role="alert">{failure}</p>
				{/if}
			</form>
		</Card>

		{#if task && taskDone(task) && !task.ok}
			<p class="text-sm text-danger" role="alert">{task.error || t('suggestions.failed')}</p>
		{:else if run}
			<Card title={t('suggestions.result.title')} flush={run.items.length > 0}>
				{#if run.items.length === 0}
					<p class="p-4 text-sm text-fg-muted">{t('suggestions.result.none')}</p>
				{:else}
					<RowList>
						{#each run.items as item (item.tmdb_id ?? item.title_id ?? item.title)}
							{@const sent = item.tmdb_id === null ? undefined : requests[item.tmdb_id]}
							<li class="flex min-w-0 items-start gap-3 px-3 py-3">
								<div class="w-14 shrink-0">
									<Poster src={posterOf(item)} title={item.title} kind={item.kind} />
								</div>
								<div class="grid min-w-0 flex-1 gap-1.5">
									<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
										<span class="font-semibold [overflow-wrap:anywhere]">{item.title}</span>
										<span class="text-xs text-fg-muted">
											{[item.year, t(kindLabel[item.kind])].filter(Boolean).join(' · ')}
										</span>
									</span>
									<p class="text-sm">{item.reason}</p>
									{#if item.based_on.length > 0}
										<p class="text-xs text-fg-muted">
											{t('suggestions.based', { titles: item.based_on.join(', ') })}
										</p>
									{/if}
									{#if item.overview}
										<p class="line-clamp-2 text-xs text-fg-faint">{item.overview}</p>
									{/if}
									<div class="flex flex-wrap items-center gap-2 pt-1">
										{#if item.state === 'available' && item.title_id !== null}
											<a
												href={resolve('/titles/[id]', { id: String(item.title_id) })}
												class={button.smallSecondary}>{t('suggestions.open')}</a
											>
										{:else if item.tmdb_id !== null && sent?.state !== 'done'}
											<button
												type="button"
												class={button.smallSecondary}
												disabled={sent?.state === 'busy'}
												onclick={() => void request(item)}
											>
												{sent?.state === 'busy'
													? t('suggestions.request.busy')
													: t('suggestions.request')}
											</button>
										{/if}
										{#if sent && sent.text}
											<span
												class={[
													'text-xs',
													sent.state === 'failed' ? 'text-danger' : 'text-fg-muted'
												]}
												role="status">{sent.text}</span
											>
										{/if}
									</div>
								</div>
							</li>
						{/each}
					</RowList>
				{/if}
			</Card>
			<p class="-mt-3 text-xs text-fg-muted">
				{#if run.understood}{t('suggestions.understood', { text: run.understood })}{/if}
				{t('suggestions.history', { count: run.history })}
				{#if run.audiobooks > 0}{t('suggestions.audiobooks', { count: run.audiobooks })}{/if}
				{#if run.left_out > 0}{t('suggestions.leftOut', { count: run.left_out })}{/if}
			</p>
		{/if}
	</div>
{/if}
