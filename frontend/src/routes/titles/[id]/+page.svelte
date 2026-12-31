<script lang="ts">
	import { ApiError } from '#lib/api/client.ts';
	import { access } from '#lib/auth/access.svelte.ts';
	import { listConnections, type Connection } from '#lib/api/connections.ts';
	import { getTitle, posterUrl, syncTitle, type TitleDetail } from '#lib/api/titles.ts';
	import BookSources from '#lib/books/BookSources.svelte';
	import Card from '#lib/components/Card.svelte';
	import EmptyState from '#lib/components/EmptyState.svelte';
	import Poster from '#lib/components/Poster.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { button } from '#lib/components/classes.ts';
	import { formatBytes, formatDate, formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import TitleBlock from '#lib/interventions/TitleBlock.svelte';
	import WatchersCard from '#lib/playback/WatchersCard.svelte';
	import Decide from '#lib/requests/Decide.svelte';
	import DeleteTitle from '#lib/titles/DeleteTitle.svelte';
	import { requestWords, seasonList } from '#lib/requests/status.ts';
	import Progress from '#lib/titles/Progress.svelte';
	import QueueItem from '#lib/titles/QueueItem.svelte';
	import Seasons from '#lib/titles/Seasons.svelte';
	import TitleSubtitles from '#lib/subtitles/TitleSubtitles.svelte';
	import TitleTranscoding from '#lib/transcoding/TitleTranscoding.svelte';
	import Timeline from '#lib/titles/Timeline.svelte';
	import TitleBadge from '#lib/titles/TitleBadge.svelte';
	import Track from '#lib/titles/Track.svelte';
	import { serviceLinks } from '#lib/titles/links.ts';
	import { kindLabel, problemTone } from '#lib/titles/status.ts';
	import { queueSources, reloadOnLive, titleEvents } from '#lib/live/live.ts';
	import { providePageTitle } from '#lib/title.svelte.ts';
	import { resolve } from '$app/paths';
	import { ArrowLeft, ExternalLink, RefreshCw, SearchX } from '@lucide/svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	/** How long "sync now" takes before the page asks again: the job waits 3 seconds. */
	const AFTER_SYNC = 6_000;

	let title = $state<TitleDetail | null>(null);
	let error = $state<ApiError | null>(null);
	let connections = $state<Connection[]>([]);
	let syncing = $state(false);

	providePageTitle(() => title?.name ?? t('titles.title'));

	async function load(id: number): Promise<void> {
		try {
			title = await getTitle(id);
			error = null;
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		}
	}

	$effect(() => {
		title = null;
		void load(data.id);
	});

	// Everything that happens to this title, and while it loads every run of the queues.
	$effect(() => {
		const id = data.id;
		const stopEvents = reloadOnLive(() => void load(id), {
			events: [...titleEvents, 'action.'],
			filter: (event) => event.title_id === id
		});
		const stopRuns = reloadOnLive(
			() => {
				if (title?.id === id && title.queue.length > 0) void load(id);
			},
			{ sources: queueSources }
		);
		return () => {
			stopEvents();
			stopRuns();
		};
	});

	// A reader sees no connections, so no links into Radarr or Sonarr either.
	$effect(() => {
		if (access.readOnly) return;
		listConnections()
			.then((found) => (connections = found))
			.catch(() => (connections = []));
	});

	async function syncNow(): Promise<void> {
		if (!title) return;
		syncing = true;
		const id = title.id;
		try {
			await syncTitle(id);
			await new Promise((done) => setTimeout(done, AFTER_SYNC));
			await load(id);
		} catch (cause) {
			error = cause instanceof ApiError ? cause : new ApiError(null);
		} finally {
			syncing = false;
		}
	}

	const links = $derived(title ? serviceLinks(title, connections) : []);
	const instance = $derived(title?.instances[0] ?? null);
	const manager = $derived(title?.kind === 'series' ? 'Sonarr' : 'Radarr');
	const meta = $derived(
		title
			? [
					title.year,
					t(kindLabel[title.kind]),
					title.original_name !== title.name ? title.original_name : null
				]
					.filter(Boolean)
					.join(' · ')
			: ''
	);
</script>

<div class="mb-4">
	<a
		href={resolve('/titles')}
		class="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg"
	>
		<ArrowLeft class="size-4" aria-hidden="true" />
		{t('titles.title')}
	</a>
</div>

{#if error && !title}
	<EmptyState
		icon={SearchX}
		title={error.status === 404 ? t('titles.detail.missing') : undefined}
		text={error.status === 404 ? t('titles.detail.missingText') : t('titles.error')}
	>
		{#if error.status !== 404}
			<button type="button" class={button.secondary} onclick={() => load(data.id)}
				>{t('common.retry')}</button
			>
		{/if}
	</EmptyState>
{:else if !title}
	<p class="text-sm text-fg-muted">{t('common.loading')}</p>
{:else}
	<div class="grid max-w-6xl grid-cols-[minmax(0,1fr)] gap-6 uw:max-w-none" data-page="detail">
		<header
			class="grid grid-cols-[6.5rem_minmax(0,1fr)] items-start gap-4 sm:grid-cols-[11rem_minmax(0,1fr)] sm:gap-6"
		>
			<Poster src={posterUrl(title, 'large')} title={title.name} kind={title.kind} />
			<div class="grid min-w-0 content-start gap-3">
				<div class="grid gap-1">
					<h1 class="title-admin [overflow-wrap:anywhere]">{title.name}</h1>
					<p class="[overflow-wrap:anywhere] text-fg-muted">{meta}</p>
				</div>
				<div class="flex flex-wrap items-center gap-x-3 gap-y-2">
					<TitleBadge {title} />
					{#if title.episodes && title.episodes.episodes > 0}
						<span class="text-sm text-fg-muted"
							>{t('titles.episodes', {
								files: title.episodes.files,
								episodes: title.episodes.episodes
							})}</span
						>
					{/if}
					<span class="text-sm text-fg-muted">
						{t('titles.changed')}
						<time
							datetime={title.status_changed_at}
							title={formatDateTime(title.status_changed_at, i18n.locale)}
							>{formatRelative(title.status_changed_at, i18n.locale)}</time
						>
					</span>
				</div>
				{#if title.problem && title.problem_detail}
					<p
						class={[
							'max-w-2xl text-sm [overflow-wrap:anywhere]',
							problemTone[title.problem] === 'danger' ? 'text-danger' : 'text-warn'
						]}
					>
						{title.problem_detail}
					</p>
				{/if}
				{#if title.progress !== null && title.status === 'downloading' && title.problem !== 'download_failed'}
					<div class="max-w-md"><Progress value={title.progress} label={title.name} /></div>
				{/if}
				<div class="flex flex-wrap items-center gap-2">
					{#each links as link (link.href)}
						<a
							href={link.href}
							target="_blank"
							rel="external noreferrer"
							class={[button.secondary, 'inline-flex items-center gap-1.5']}
						>
							{t('titles.detail.open', { service: link.name })}
							<ExternalLink class="size-3.5" aria-hidden="true" />
						</a>
					{/each}
					{#if !access.readOnly}
						<button
							type="button"
							class={[button.quiet, 'inline-flex items-center gap-1.5']}
							disabled={syncing}
							onclick={syncNow}
							title={t('titles.detail.syncHelp')}
						>
							<RefreshCw class={['size-3.5', syncing && 'animate-spin']} aria-hidden="true" />
							{syncing ? t('titles.detail.syncing') : t('titles.detail.sync')}
						</button>
					{/if}
				</div>
			</div>
		</header>

		<TitleBlock titleId={title.id} />

		<Card title={t('titles.track.title')} text={t('titles.track.text')}>
			<Track steps={title.steps} problem={title.problem} />
		</Card>

		<div
			class="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]"
		>
			<div class="grid grid-cols-[minmax(0,1fr)] gap-6">
				{#if title.queue.length > 0}
					<Card title={t('titles.download.title')} flush>
						<ul class="divide-y divide-border">
							{#each title.queue as item (item.key)}
								<li class="px-4 py-3"><QueueItem {item} /></li>
							{/each}
						</ul>
					</Card>
				{/if}

				{#if title.kind === 'series' && title.seasons.length > 0}
					<Card title={t('titles.seasons.title')} text={t('titles.seasons.text')}>
						<Seasons titleId={title.id} seasons={title.seasons} />
					</Card>
				{/if}

				<TitleSubtitles
					titleId={title.id}
					version={(title.subtitles?.missing ?? []).join(',') +
						`:${title.subtitles?.episodes_missing ?? 0}`}
				/>

				<Card title={t('titles.timeline.title')} text={t('titles.timeline.text')}>
					{#if title.timeline.length > 0}
						<Timeline entries={title.timeline} />
					{:else}
						<p class="text-sm text-fg-muted">{t('titles.timeline.empty')}</p>
					{/if}
				</Card>
			</div>

			<div class="grid grid-cols-[minmax(0,1fr)] gap-6">
				{#key title.id}<BookSources titleId={title.id} />{/key}

				<Card title={t('titles.requests.title')}>
					{#if title.requests.length === 0}
						<p class="text-sm text-fg-muted">{t('titles.requests.none')}</p>
					{:else}
						<ul class="grid gap-3 text-sm">
							{#each title.requests as request (request.id)}
								{@const word = requestWords[request.status]}
								<li class="grid gap-1">
									<span class="flex flex-wrap items-center gap-2">
										<StatusBadge label={t(word.label)} tone={word.tone} />
										{#if request.is_4k}<span class="text-xs font-semibold">4K</span>{/if}
										{#if request.seasons.length}
											<span class="text-xs text-fg-muted">{seasonList(request.seasons)}</span>
										{/if}
									</span>
									<span class="text-fg-muted">
										{t('titles.requests.by', { person: request.requested_by ?? '–' })} ·
										<time
											datetime={request.requested_at}
											title={formatDateTime(request.requested_at, i18n.locale)}
											>{formatRelative(request.requested_at, i18n.locale)}</time
										>
									</span>
									{#if request.decided_by && request.status !== 'pending'}
										<span class="text-xs text-fg-muted"
											>{t('titles.requests.decidedBy', { person: request.decided_by })}</span
										>
									{/if}
									{#if request.status === 'pending' && !access.readOnly}
										<Decide
											requestId={request.id}
											name={title.name}
											ondecided={() => load(title?.id ?? data.id)}
										/>
									{/if}
								</li>
							{/each}
						</ul>
					{/if}
				</Card>

				{#if title.jellyfin_url && !access.readOnly}
					<WatchersCard titleId={title.id} kind={title.kind} />
				{/if}

				<Card title={t('titles.facts.title', { service: manager })}>
					{#if instance}
						<dl class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
							<dt class="text-fg-muted">{t('titles.facts.monitored')}</dt>
							<dd>{instance.monitored ? t('titles.facts.yes') : t('titles.facts.no')}</dd>
							{#if instance.quality_profile}
								<dt class="text-fg-muted">{t('titles.facts.profile')}</dt>
								<dd>{instance.quality_profile}</dd>
							{/if}
							{#if instance.quality}
								<dt class="text-fg-muted">{t('titles.facts.quality')}</dt>
								<dd>{instance.quality}</dd>
							{/if}
							{#if instance.size_bytes > 0}
								<dt class="text-fg-muted">{t('titles.facts.size')}</dt>
								<dd>{formatBytes(instance.size_bytes, i18n.locale)}</dd>
							{/if}
							{#if instance.released_at && title.kind === 'movie'}
								<dt class="text-fg-muted">{t('titles.facts.released')}</dt>
								<dd>{formatDate(instance.released_at, i18n.locale)}</dd>
							{/if}
							{#if instance.added_at}
								<dt class="text-fg-muted">{t('titles.facts.added')}</dt>
								<dd>{formatDate(instance.added_at, i18n.locale)}</dd>
							{/if}
						</dl>
					{:else}
						<p class="text-sm text-fg-muted">{t('titles.facts.none', { service: manager })}</p>
					{/if}
					<p class="flex flex-wrap gap-x-3 font-mono text-xs text-fg-muted">
						{#if title.tmdb_id}<span>TMDB {title.tmdb_id}</span>{/if}
						{#if title.tvdb_id}<span>TVDB {title.tvdb_id}</span>{/if}
						{#if title.imdb_id}<span>{title.imdb_id}</span>{/if}
					</p>
					{#if instance && !access.readOnly}
						{#key title.id}
							<DeleteTitle
								titleId={title.id}
								service={manager}
								ondeleted={() => load(title?.id ?? data.id)}
							/>
						{/key}
					{/if}
				</Card>

				{#if !access.readOnly}
					<TitleTranscoding titleId={title.id} />
				{/if}
			</div>
		</div>
	</div>
{/if}
