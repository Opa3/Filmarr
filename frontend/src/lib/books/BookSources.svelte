<script lang="ts">
	import { getTitleBook, type Book } from '#lib/api/books.ts';
	import Card from '#lib/components/Card.svelte';
	import { i18n, t } from '#lib/i18n/index.svelte.ts';
	import { ExternalLink } from '@lucide/svelte';
	import { inLanguage, nameList, titleLines } from './names.ts';

	/**
	 * The book behind a film or series, on its page. Shows nothing while the switch is
	 * off, when no book is known and when Wikidata does not answer: a card that says "nothing
	 * here" on every page would only be in the way.
	 */
	let { titleId }: { titleId: number } = $props();

	let books = $state<Book[]>([]);

	$effect(() => {
		const id = titleId;
		books = [];
		getTitleBook(id)
			.then((found) => {
				if (id === titleId) books = found.state === 'found' ? found.books : [];
			})
			.catch(() => {
				if (id === titleId) books = [];
			});
	});

	function seriesLine(book: Book): string | null {
		if (!book.series) return null;
		const series = inLanguage(book.series.names, i18n.locale);
		return book.series.position
			? t('books.series.position', { position: book.series.position, series })
			: t('books.series.member', { series });
	}
</script>

{#if books.length > 0}
	<Card title={t('books.title')} text={t('books.text')}>
		<ul class="grid gap-4 text-sm">
			{#each books as book (book.id)}
				{@const lines = titleLines(book.titles, i18n.locale)}
				{@const series = seriesLine(book)}
				<li class="grid gap-0.5">
					<p class="font-semibold [overflow-wrap:anywhere]">{lines.main}</p>
					{#if lines.other}
						<p class="[overflow-wrap:anywhere] text-fg-muted">{lines.other}</p>
					{/if}
					<p class="[overflow-wrap:anywhere] text-fg-muted">
						{t('books.by', { authors: nameList(book.authors, t('books.and')) })}{book.year
							? ` · ${book.year}`
							: ''}
					</p>
					{#if series}<p class="[overflow-wrap:anywhere] text-fg-muted">{series}</p>{/if}
					{#if book.is_series}<p class="text-fg-muted">{t('books.wholeSeries')}</p>{/if}
					<a
						href={book.url}
						target="_blank"
						rel="external noreferrer"
						class="mt-1 inline-flex w-fit items-center gap-1 text-xs link"
					>
						{t('books.source')}
						<ExternalLink class="size-3" aria-hidden="true" />
					</a>
					{#if book.audiobook}
						{@const audiobook = book.audiobook}
						<div class="mt-2 grid gap-0.5 border-t border-border pt-2">
							<p class="text-xs text-fg-muted">{t('books.audiobook')}</p>
							<p class="font-semibold [overflow-wrap:anywhere]">{audiobook.title}</p>
							{#if audiobook.narrators.length > 0}
								<p class="[overflow-wrap:anywhere] text-fg-muted">
									{t('books.audiobook.narrators', {
										narrators: nameList(audiobook.narrators, t('books.and'))
									})}
								</p>
							{/if}
							{#if audiobook.owned}
								<p class="text-fg-muted">{t('books.audiobook.owned')}</p>
							{:else if audiobook.requested}
								<p class="text-fg-muted">{t('books.audiobook.requested')}</p>
							{/if}
							<a
								href={audiobook.url}
								target="_blank"
								rel="external noreferrer"
								class="mt-1 inline-flex w-fit items-center gap-1 text-xs link"
							>
								{t('books.audiobook.open')}
								<ExternalLink class="size-3" aria-hidden="true" />
							</a>
						</div>
					{/if}
				</li>
			{/each}
		</ul>
	</Card>
{/if}
