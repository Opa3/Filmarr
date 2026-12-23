<script lang="ts">
	import {
		dismissIntervention,
		failureOf,
		reopenIntervention,
		runOption,
		snoozeIntervention,
		type ActionChoice,
		type Intervention,
		type InterventionOption
	} from '#lib/api/interventions.ts';
	import { adviceSwitch } from '#lib/ai/switch.svelte.ts';
	import type { Advice } from '#lib/api/advice.ts';
	import { posterUrl } from '#lib/api/titles.ts';
	import MoreMenu from '#lib/components/MoreMenu.svelte';
	import Poster from '#lib/components/Poster.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import Progress from '#lib/titles/Progress.svelte';
	import { access } from '#lib/auth/access.svelte.ts';
	import { button, input } from '#lib/components/classes.ts';
	import { formatDateTime, formatRelative } from '#lib/format.ts';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import type { Text } from '#lib/i18n/translate.ts';
	import { kindLabel as titleKindLabel } from '#lib/titles/status.ts';
	import { resolve } from '$app/paths';
	import { Sparkles } from '@lucide/svelte';
	import AdviceBox from './AdviceBox.svelte';
	import { interventionCount } from './count.svelte.ts';
	import ImportPreview from './ImportPreview.svelte';
	import ReleasePicker from './ReleasePicker.svelte';
	import ReplacePreview from './ReplacePreview.svelte';
	import { scanMessage } from './scan.ts';
	import SubtitlePicker from './SubtitlePicker.svelte';
	import {
		confirmLabel,
		confirmText,
		failureText,
		isActive,
		kindLabel,
		kindTone,
		optionHint,
		optionLabel,
		personOf,
		serviceOf,
		isLead,
		splitOptions,
		stepOf,
		type Step
	} from './options.ts';

	/**
	 * One intervention: why, in one sentence, with the poster and the title, and at most three
	 * options as buttons that say what they do; the rest behind "more". An option that needs a
	 * choice (a release, the files of an import, a subtitle, a reason) or a second click opens
	 * below the buttons first. `withTitle`: `false` on the page of the title itself.
	 */
	let {
		intervention,
		withTitle = true,
		onchange
	}: {
		intervention: Intervention;
		withTitle?: boolean;
		/** The intervention as it is now, after a decision. */
		onchange: (next: Intervention) => void;
	} = $props();

	let opened = $state<{ option: InterventionOption; step: Step } | null>(null);
	let busy = $state(false);
	let problem = $state<Text | null>(null);
	let done = $state<{ option: InterventionOption; ok: boolean; message: string } | null>(null);
	let reason = $state('');
	let comment = $state('');
	/** What the AI would choose, once asked and sure enough to point at an option. */
	let advice = $state<Advice | null>(null);
	const headId = $props.id();

	const title = $derived(intervention.title);
	const active = $derived(isActive(intervention));
	const options = $derived(splitOptions(intervention));
	/** What Seerr calls a reported title that Filmarr does not know. */
	const mediaName = $derived(
		typeof intervention.data.media_name === 'string' ? intervention.data.media_name : null
	);
	const name = $derived(
		title?.name ?? mediaName ?? serviceOf(intervention) ?? t(kindLabel(intervention.kind))
	);
	const href = $derived(title ? resolve('/titles/[id]', { id: String(title.id) }) : null);
	const meta = $derived(
		title ? [title.year, t(titleKindLabel[title.kind])].filter(Boolean).join(' · ') : ''
	);
	const detail = $derived(
		intervention.detail && !intervention.reason.includes(intervention.detail)
			? intervention.detail
			: null
	);
	const person = $derived(personOf(intervention.decided_by));
	/** "Rat der KI" (FP-23.2): only where the choice is open, and only when switched on. */
	const advisable = $derived(
		adviceSwitch.on && intervention.advisable && active && !intervention.working && !access.readOnly
	);
	const recommended = $derived(advisable ? (advice?.option ?? null) : null);

	function choose(option: InterventionOption): void {
		problem = null;
		done = null;
		const step = stepOf(option);
		if (step === null) {
			opened = null;
			void run(option);
		} else {
			opened = opened?.option === option ? null : { option, step };
		}
	}

	async function run(option: InterventionOption, choice: ActionChoice = {}): Promise<void> {
		busy = true;
		problem = null;
		try {
			const result = await runOption(intervention.id, option, choice, i18n.locale);
			opened = null;
			reason = '';
			comment = '';
			done = { option, ok: result.ok, message: result.message };
			onchange(result.intervention);
			void interventionCount.refresh();
		} catch (error) {
			const failure = failureOf(error);
			problem = failureText(failure);
			// What the panel shows is no longer there: the next click looks again.
			if (failure.done === 'file_deleted' || failure.code === 'changed') opened = null;
		} finally {
			busy = false;
		}
	}

	/** Putting off, leaving and opening again change nothing in a service. */
	async function decide(action: () => Promise<Intervention>): Promise<void> {
		busy = true;
		problem = null;
		done = null;
		opened = null;
		try {
			onchange(await action());
			void interventionCount.refresh();
		} catch (error) {
			problem = failureText(failureOf(error));
		} finally {
			busy = false;
		}
	}

	const snoozeDay = () => decide(() => snoozeIntervention(intervention.id, 24, i18n.locale));
	const snoozeWeek = () => decide(() => snoozeIntervention(intervention.id, 24 * 7, i18n.locale));
	const dismiss = () => decide(() => dismissIntervention(intervention.id, i18n.locale));
	const reopen = () => decide(() => reopenIntervention(intervention.id, i18n.locale));

	const menuEntry =
		'grid gap-0.5 rounded-md px-2.5 py-2 text-left text-sm hover:bg-surface-hover disabled:opacity-50';
</script>

<article
	aria-labelledby={withTitle ? headId : undefined}
	aria-label={withTitle ? undefined : t(kindLabel(intervention.kind))}
	class="flex min-w-0 gap-4 rounded-lg border border-border bg-surface-raised p-4"
>
	{#if withTitle && title && href}
		<a {href} class="w-14 shrink-0 sm:w-20" tabindex="-1" aria-hidden="true">
			<Poster src={posterUrl(title, 'small')} title={title.name} kind={title.kind} />
		</a>
	{/if}

	<div class="grid min-w-0 flex-1 content-start gap-2">
		{#if withTitle}
			<h2 id={headId} class="flex min-w-0 flex-wrap items-baseline gap-x-2">
				{#if href}
					<a {href} class="font-semibold [overflow-wrap:anywhere] hover:underline">{name}</a>
				{:else}
					<span class="font-semibold [overflow-wrap:anywhere]">{name}</span>
				{/if}
				{#if meta}<span class="text-xs text-fg-muted">{meta}</span>{/if}
			</h2>
		{/if}

		<div class="flex flex-wrap items-center gap-x-3 gap-y-1">
			<StatusBadge label={t(kindLabel(intervention.kind))} tone={kindTone[intervention.kind]} />
			<span class="text-xs text-fg-muted">
				{#if intervention.state === 'resolved' && intervention.closed_at}
					{t('interventions.state.resolved', {
						time: formatRelative(intervention.closed_at, i18n.locale)
					})}
				{:else if intervention.state === 'dismissed'}
					{t('interventions.state.dismissed')}
				{:else if intervention.state === 'snoozed' && intervention.snoozed_until}
					{t('interventions.state.snoozed', {
						time: formatDateTime(intervention.snoozed_until, i18n.locale)
					})}
				{:else}
					<time
						datetime={intervention.since}
						title={formatDateTime(intervention.since, i18n.locale)}
						>{t('interventions.since', {
							time: formatRelative(intervention.since, i18n.locale)
						})}</time
					>
				{/if}
			</span>
		</div>

		<p class="max-w-3xl [overflow-wrap:anywhere]">{intervention.reason}</p>
		{#if detail}
			<p class="max-w-3xl text-xs [overflow-wrap:anywhere] text-fg-muted">{detail}</p>
		{/if}
		{#if intervention.kind === 'subtitles_missing' && !title}
			<p>
				<a href={resolve('/subtitles')} class="text-sm font-semibold underline hover:no-underline"
					>{t('interventions.subtitles.open')}</a
				>
			</p>
		{/if}

		{#if intervention.progress && active}
			{@const progress = intervention.progress}
			<div class="grid max-w-md min-w-0 gap-1">
				<p class={['text-sm', progress.phase === 'over' ? 'text-warn' : 'text-info']} role="status">
					{t(scanMessage(progress), {
						time: progress.finished_at ? formatRelative(progress.finished_at, i18n.locale) : ''
					})}
				</p>
				{#if progress.phase === 'running' && progress.share !== null}
					<Progress value={progress.share} label={t('interventions.scan.label')} />
				{/if}
			</div>
		{:else if intervention.working && intervention.action}
			<p class="text-sm text-info" role="status">
				{t('interventions.working', { option: t(optionLabel(intervention.action)) })}
				{#if person}<span class="text-fg-muted">· {t('interventions.decidedBy', { person })}</span
					>{/if}
			</p>
		{:else if intervention.action_error && intervention.action && active}
			<p class="max-w-3xl text-sm [overflow-wrap:anywhere] text-danger">
				{t('interventions.lastError', {
					option: t(optionLabel(intervention.action)),
					error: intervention.action_error
				})}
			</p>
		{:else if !active && intervention.action && person}
			<p class="text-xs text-fg-muted">
				{t(optionLabel(intervention.action))} · {t('interventions.decidedBy', { person })}
			</p>
		{/if}

		{#if done && !intervention.working}
			<p class={['text-sm', done.ok ? 'text-ok' : 'text-warn']} role="status">
				{done.ok
					? t('interventions.done.ok', { option: t(optionLabel(done.option)) })
					: t('interventions.done.notOk', {
							option: t(optionLabel(done.option)),
							message: done.message
						})}
			</p>
		{/if}

		{#if active && !intervention.working && !access.readOnly}
			<div class="flex flex-wrap items-center gap-2 pt-1">
				{#each options.shown as option, index (option)}
					<button
						type="button"
						class={[
							index === 0 && isLead(option)
								? button.primary
								: [button.secondary, 'aria-expanded:bg-surface-sunken'],
							recommended === option && 'inline-flex items-center gap-1.5 ring-2 ring-accent'
						]}
						title={recommended === option
							? `${t('advice.marker')}. ${t(optionHint(option))}`
							: t(optionHint(option))}
						aria-expanded={stepOf(option) ? opened?.option === option : undefined}
						disabled={busy}
						onclick={() => choose(option)}
					>
						{#if recommended === option}
							<Sparkles class="size-3.5" aria-hidden="true" />
						{/if}
						{t(optionLabel(option))}
						{#if recommended === option}
							<span class="sr-only">({t('advice.marker')})</span>
						{/if}
					</button>
				{/each}
				{#if options.shown.length === 0}
					<button type="button" class={button.secondary} disabled={busy} onclick={snoozeDay}
						>{t('interventions.snooze.day')}</button
					>
					<button type="button" class={button.quiet} disabled={busy} onclick={dismiss}
						>{t('interventions.dismiss')}</button
					>
				{:else}
					<MoreMenu label={t('interventions.more.label', { name })}>
						{#snippet children(close)}
							{#each options.more as option (option)}
								<button
									type="button"
									class={menuEntry}
									disabled={busy}
									onclick={() => {
										close();
										choose(option);
									}}
								>
									<span class="flex items-center gap-1.5 font-medium">
										{t(optionLabel(option))}
										{#if recommended === option}
											<Sparkles class="size-3.5 text-accent" aria-hidden="true" />
											<span class="sr-only">({t('advice.marker')})</span>
										{/if}
									</span>
									<span class="text-xs text-fg-muted">{t(optionHint(option))}</span>
								</button>
							{/each}
							{#if options.more.length > 0}
								<hr class="my-1 border-border" />
							{/if}
							{#if intervention.state === 'snoozed'}
								<button
									type="button"
									class={menuEntry}
									onclick={() => {
										close();
										void reopen();
									}}>{t('interventions.reopen')}</button
								>
							{:else}
								<button
									type="button"
									class={menuEntry}
									onclick={() => {
										close();
										void snoozeDay();
									}}>{t('interventions.snooze.day')}</button
								>
								<button
									type="button"
									class={menuEntry}
									onclick={() => {
										close();
										void snoozeWeek();
									}}>{t('interventions.snooze.week')}</button
								>
							{/if}
							<button
								type="button"
								class={menuEntry}
								onclick={() => {
									close();
									void dismiss();
								}}>{t('interventions.dismiss')}</button
							>
						{/snippet}
					</MoreMenu>
				{/if}
			</div>
		{:else if intervention.state === 'dismissed' && !intervention.closed_at && !access.readOnly}
			<div class="pt-1">
				<button type="button" class={button.secondary} disabled={busy} onclick={reopen}
					>{t('interventions.reopen')}</button
				>
			</div>
		{/if}

		{#if advisable}
			<AdviceBox
				interventionId={intervention.id}
				options={intervention.options}
				onadvice={(next) => (advice = next)}
			/>
		{/if}

		{#if opened && active}
			{@const option = opened.option}
			<div class="mt-1 grid min-w-0 gap-3 border-t border-border pt-3">
				{#if opened.step === 'releases'}
					<ReleasePicker
						interventionId={intervention.id}
						replacing={option === 'other_release'}
						{busy}
						onpick={(hit) => run(option, { release_id: hit.id })}
					/>
					<span>
						<button type="button" class={button.quiet} onclick={() => (opened = null)}
							>{t('interventions.close')}</button
						>
					</span>
				{:else if opened.step === 'import'}
					<ImportPreview
						interventionId={intervention.id}
						{busy}
						onimport={() => run(option)}
						oncancel={() => (opened = null)}
					/>
				{:else if opened.step === 'replace'}
					<ReplacePreview
						interventionId={intervention.id}
						service={serviceOf(intervention) ?? 'Radarr/Sonarr'}
						{busy}
						onreplace={(fileId) => run(option, { file_id: fileId })}
						oncancel={() => (opened = null)}
					/>
				{:else if opened.step === 'subtitles'}
					<SubtitlePicker
						interventionId={intervention.id}
						{busy}
						onpick={(hit) => run(option, { subtitle_id: hit.id })}
					/>
					<span>
						<button type="button" class={button.quiet} onclick={() => (opened = null)}
							>{t('interventions.close')}</button
						>
					</span>
				{:else if opened.step === 'reason'}
					<form
						class="grid w-full max-w-sm gap-2"
						onsubmit={(event) => {
							event.preventDefault();
							void run(option, reason.trim() ? { reason: reason.trim() } : {});
						}}
					>
						<label for="{headId}-reason" class="text-xs font-semibold text-fg-muted"
							>{t('interventions.decline.reason')}</label
						>
						<input
							id="{headId}-reason"
							class={[input, 'w-full']}
							bind:value={reason}
							maxlength={500}
							placeholder={t('interventions.decline.placeholder')}
							autocomplete="off"
						/>
						<span class="flex flex-wrap gap-2">
							<button type="submit" class={button.danger} disabled={busy}
								>{t('interventions.decline.now')}</button
							>
							<button
								type="button"
								class={button.quiet}
								disabled={busy}
								onclick={() => (opened = null)}>{t('interventions.cancel')}</button
							>
						</span>
					</form>
				{:else if opened.step === 'comment'}
					<form
						class="grid w-full max-w-md gap-2"
						onsubmit={(event) => {
							event.preventDefault();
							if (comment.trim()) void run(option, { comment: comment.trim() });
						}}
					>
						<label for="{headId}-comment" class="text-xs font-semibold text-fg-muted"
							>{t('interventions.comment.label')}</label
						>
						<textarea
							id="{headId}-comment"
							class={[input, 'min-h-20 w-full']}
							bind:value={comment}
							maxlength={1000}
							required
							placeholder={t('interventions.comment.placeholder')}></textarea>
						<span class="flex flex-wrap gap-2">
							<button type="submit" class={button.primary} disabled={busy || !comment.trim()}
								>{t('interventions.comment.now')}</button
							>
							<button
								type="button"
								class={button.quiet}
								disabled={busy}
								onclick={() => (opened = null)}>{t('interventions.cancel')}</button
							>
						</span>
					</form>
				{:else if opened.step === 'confirm'}
					{@const sentence = confirmText(intervention, option)}
					<p class="max-w-2xl text-sm [overflow-wrap:anywhere]">
						{t(sentence.key, sentence.params)}
					</p>
					<span class="flex flex-wrap gap-2">
						<button type="button" class={button.danger} disabled={busy} onclick={() => run(option)}
							>{t(confirmLabel(option))}</button
						>
						<button
							type="button"
							class={button.quiet}
							disabled={busy}
							onclick={() => (opened = null)}>{t('interventions.cancel')}</button
						>
					</span>
				{/if}
			</div>
		{/if}

		{#if problem}
			<p class="max-w-2xl text-sm [overflow-wrap:anywhere] text-danger" role="alert">
				{t(problem.key, problem.params)}
			</p>
		{/if}
	</div>
</article>
