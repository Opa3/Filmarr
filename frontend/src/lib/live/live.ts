/**
 * Live updates from `/api/v1/live` (Server-Sent Events, docs/ueberblick.md#live-aktualisierung).
 *
 * One connection per browser tab, opened while at least one page listens and closed when the
 * last one stops. The browser reconnects by itself and the server then sends the events that
 * were missed. Pages reload their data when something that matters to them arrives, instead of
 * asking every few seconds.
 */
import { API_BASE } from '#lib/api/client.ts';

/** A new entry of the history. */
export interface LiveEvent {
	id: number;
	occurred_at: string;
	/** Dotted name such as `title.imported` or `request.created`. */
	event_type: string;
	actor: string;
	message: string | null;
	data: Record<string, unknown>;
	connection_id: number | null;
	title_id: number | null;
}

/**
 * `event`: something happened. `sync`: sources of the sync ran (the queue and the progress of
 * downloads may have changed without an event). `reset`: too much was missed, reload everything.
 */
export type LiveSignal =
	{ kind: 'event'; event: LiveEvent } | { kind: 'sync'; sources: string[] } | { kind: 'reset' };

export type LiveHandler = (signal: LiveSignal) => void;

interface Source {
	addEventListener(type: string, listener: (message: MessageEvent<string>) => void): void;
	close(): void;
}

export type SourceFactory = (url: string) => Source;

const browserSource: SourceFactory = (url) => new EventSource(url);

function parse<T>(text: string): T | null {
	try {
		return JSON.parse(text) as T;
	} catch {
		return null;
	}
}

export class LiveConnection {
	#source: Source | null = null;
	#handlers = new Set<LiveHandler>();
	readonly #create: SourceFactory | null;

	constructor(
		create: SourceFactory | null = typeof EventSource === 'undefined' ? null : browserSource
	) {
		this.#create = create;
	}

	get open(): boolean {
		return this.#source !== null;
	}

	/** Listen until the returned function is called. */
	subscribe(handler: LiveHandler): () => void {
		this.#handlers.add(handler);
		this.#connect();
		return () => {
			this.#handlers.delete(handler);
			if (this.#handlers.size === 0) this.#disconnect();
		};
	}

	#connect(): void {
		if (this.#source || !this.#create) return;
		const source = this.#create(`${API_BASE}/live`);
		source.addEventListener('history', (message) => {
			const event = parse<LiveEvent>(message.data);
			if (event) this.#emit({ kind: 'event', event });
		});
		source.addEventListener('sync', (message) => {
			const sources = parse<{ sources?: unknown }>(message.data)?.sources;
			if (Array.isArray(sources)) {
				this.#emit({ kind: 'sync', sources: sources.filter((s) => typeof s === 'string') });
			}
		});
		source.addEventListener('reset', () => this.#emit({ kind: 'reset' }));
		this.#source = source;
	}

	#disconnect(): void {
		this.#source?.close();
		this.#source = null;
	}

	#emit(signal: LiveSignal): void {
		for (const handler of [...this.#handlers]) handler(signal);
	}
}

export const live = new LiveConnection();

/** `kinds` holds full names (`title.imported`) or prefixes ending in a dot (`request.`). */
export function matches(eventType: string, kinds: readonly string[]): boolean {
	return kinds.some((kind) =>
		kind.endsWith('.') ? eventType.startsWith(kind) : eventType === kind
	);
}

/** The sources of the sync that change what loads: the queues and the download clients. */
export const queueSources = [
	'radarr.queue',
	'sonarr.queue',
	'sabnzbd.downloads',
	'qbittorrent.downloads'
] as const;

/** The events of films and series, as `matches` reads them. */
export const titleEvents = ['request.', 'title.', 'release.', 'download.', 'subtitles.'] as const;

export interface ReloadOptions {
	/** Event types or prefixes; left out: no event reloads. */
	events?: readonly string[];
	/** Only events this returns true for. */
	filter?: (event: LiveEvent) => boolean;
	/** A run of one of these sources reloads; left out: no run does. */
	sources?: readonly string[];
	/** Several signals in a row cause one reload after this many milliseconds. */
	delay?: number;
	connection?: LiveConnection;
}

export function wanted(signal: LiveSignal, options: ReloadOptions): boolean {
	switch (signal.kind) {
		case 'reset':
			return true;
		case 'sync':
			return !!options.sources && signal.sources.some((s) => options.sources?.includes(s));
		case 'event':
			return (
				!!options.events &&
				matches(signal.event.event_type, options.events) &&
				(!options.filter || options.filter(signal.event))
			);
	}
}

/**
 * Calls `reload` when something that matters arrives (and after a reset). Returns the function
 * that stops listening, so it fits `$effect(() => reloadOnLive(load, {...}))`.
 */
export function reloadOnLive(reload: () => void, options: ReloadOptions = {}): () => void {
	const { delay = 300, connection = live } = options;
	let timer: ReturnType<typeof setTimeout> | null = null;
	const stop = connection.subscribe((signal) => {
		if (!wanted(signal, options) || timer !== null) return;
		timer = setTimeout(() => {
			timer = null;
			reload();
		}, delay);
	});
	return () => {
		if (timer !== null) clearTimeout(timer);
		stop();
	};
}
