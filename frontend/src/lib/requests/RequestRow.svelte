<script lang="ts">
	import type { Decision, RequestEntry } from '#lib/api/requests.ts';
	import { posterUrl } from '#lib/api/titles.ts';
	import Poster from '#lib/components/Poster.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import Progress from '#lib/titles/Progress.svelte';
	import TitleBadge from '#lib/titles/TitleBadge.svelte';
	import { kindLabel } from '#lib/titles/status.ts';
	import { resolve } from '$app/paths';
	import Decide from './Decide.svelte';
	import { requestWords, seasonList } from './status.ts';

	/**
	 * A request as a row: the title, where the request stands, who asked and when. A waiting
	 * one can be decided right here; once approved, the row shows where its title stands.
	 * `onperson`: the name of the person filters the list (left out: plain text).
	 */
	let {
		request,
		ondecided,
		onperson
	}: {
		request: RequestEntry;
		ondecided: (decision: Decision) => void;
		onperson?: (person: string) => void;
	} = $props();

	const title = $derived(request.title);
	const word = $derived(requestWords[request.status] ?? requestWords.pending);
	const meta = $derived(
		[title.year, t(kindLabel[title.kind]), seasonList(request.seasons), request.is_4k && '4K']
			.filter(Boolean)
			.join(' · ')
	);
	/** Approved: where the title stands, unless that says the same as the request. */
	const onTheWay = $derived(
		(request.status === 'approved' || request.status === 'completed') &&
			!['requested', 'approved', 'declined'].includes(title.status)
	);
	const href = $derived(resolve('/titles/[id]', { id: String(title.id) }));
</script>

<li class="flex min-w-0 flex-wrap items-start gap-x-3 gap-y-3 px-3 py-3">
	<a {href} class="w-12 shrink-0" tabindex="-1" aria-hidden="true">
		<Poster src={posterUrl(title, 'small')} title={title.name} kind={title.kind} />
	</a>
	<div class="grid min-w-0 flex-[1_1_14rem] gap-1.5">
		<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
			<a {href} class="font-semibold [overflow-wrap:anywhere] hover:underline">{title.name}</a>
			<span class="text-xs text-fg-muted">{meta}</span>
		</span>
		<span class="flex flex-wrap items-center gap-x-3 gap-y-1">
			<StatusBadge label={t(word.label)} tone={word.tone} />
			{#if onTheWay}<TitleBadge {title} />{/if}
		</span>
		<span class="text-xs text-fg-muted">
			{#if request.requested_by && onperson}
				{@const person = request.requested_by}
				{t('requests.by')}
				<button
					type="button"
					class="font-medium text-fg hover:underline"
					title={t('requests.person.filter', { person })}
					onclick={() => onperson(person)}>{person}</button
				>
			{:else}
				{t('requests.by')} <span class="font-medium text-fg">{request.requested_by ?? '–'}</span>
			{/if}
			·
			<time
				datetime={request.requested_at}
				title={formatDateTime(request.requested_at, i18n.locale)}
				>{formatRelative(request.requested_at, i18n.locale)}</time
			>
			{#if request.decided_by && request.status !== 'pending'}
				· {t('requests.decidedBy', { person: request.decided_by })}
			{/if}
			{#if request.is_auto_request}· {t('requests.auto')}{/if}
		</span>
		{#if onTheWay && title.progress !== null && title.status === 'downloading' && title.problem !== 'download_failed'}
			<span class="max-w-xs"><Progress value={title.progress} label={title.name} /></span>
		{/if}
		{#if request.status === 'failed' && title.problem_detail}
			<span class="text-xs [overflow-wrap:anywhere] text-danger">{title.problem_detail}</span>
		{/if}
	</div>
	{#if request.status === 'pending'}
		<div class="ml-auto max-w-full min-w-0 shrink-0 sm:ml-0">
			<Decide requestId={request.id} name={title.name} {ondecided} />
		</div>
	{/if}
</li>
