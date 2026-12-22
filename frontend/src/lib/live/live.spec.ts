import { afterEach, describe, expect, it, vi } from 'vitest';
import {
	LiveConnection,
	matches,
	queueSources,
	reloadOnLive,
	type LiveEvent,
	type SourceFactory
} from './live.ts';

type Listener = (message: MessageEvent<string>) => void;

/** A stand-in for `EventSource` that the test sends messages through. */
function fakeSource() {
	const listeners = new Map<string, Listener>();
	const opened: string[] = [];
	let closed = 0;
	const create: SourceFactory = (url) => {
		opened.push(url);
		return {
			addEventListener: (type, listener) => listeners.set(type, listener),
			close: () => {
				closed += 1;
				listeners.clear();
			}
		};
	};
	return {
		create,
		opened,
		closed: () => closed,
		send(type: string, data: unknown) {
			listeners.get(type)?.({ data: JSON.stringify(data) } as MessageEvent<string>);
		}
	};
}

const event = (type: string, titleId: number | null = null): LiveEvent => ({
	id: 1,
	occurred_at: '2026-12-10T12:00:00Z',
	event_type: type,
	actor: 'system',
	message: null,
	data: {},
	connection_id: null,
	title_id: titleId
});

describe('LiveConnection', () => {
	it('opens one stream while somebody listens and closes it after the last one', () => {
		const source = fakeSource();
		const connection = new LiveConnection(source.create);
		const stopA = connection.subscribe(() => {});
		const stopB = connection.subscribe(() => {});

		expect(source.opened).toEqual(['/api/v1/live']);
		stopA();
		expect(connection.open).toBe(true);
		stopB();
		expect(connection.open).toBe(false);
		expect(source.closed()).toBe(1);
	});

	it('passes on events, runs of the sync and resets', () => {
		const source = fakeSource();
		const connection = new LiveConnection(source.create);
		const seen: unknown[] = [];
		connection.subscribe((signal) => seen.push(signal));

		source.send('history', event('title.imported', 3));
		source.send('sync', { sources: ['radarr.queue'] });
		source.send('reset', {});

		expect(seen).toEqual([
			{ kind: 'event', event: event('title.imported', 3) },
			{ kind: 'sync', sources: ['radarr.queue'] },
			{ kind: 'reset' }
		]);
	});
});

describe('matches', () => {
	it('takes full names and prefixes', () => {
		expect(matches('request.created', ['request.'])).toBe(true);
		expect(matches('title.imported', ['title.imported'])).toBe(true);
		expect(matches('title.added', ['title.imported'])).toBe(false);
	});
});

describe('reloadOnLive', () => {
	afterEach(() => vi.useRealTimers());

	it('reloads once for several matching signals, never for others', () => {
		vi.useFakeTimers();
		const source = fakeSource();
		const connection = new LiveConnection(source.create);
		const reload = vi.fn();
		const stop = reloadOnLive(reload, {
			events: ['title.'],
			filter: (item) => item.title_id === 3,
			sources: queueSources,
			connection
		});

		source.send('history', event('title.imported', 4));
		source.send('history', event('connection.down', 3));
		source.send('sync', { sources: ['jellyfin.library'] });
		vi.advanceTimersByTime(1000);
		expect(reload).not.toHaveBeenCalled();

		source.send('history', event('title.imported', 3));
		source.send('sync', { sources: ['sabnzbd.downloads'] });
		vi.advanceTimersByTime(1000);
		expect(reload).toHaveBeenCalledTimes(1);

		source.send('reset', {});
		vi.advanceTimersByTime(1000);
		expect(reload).toHaveBeenCalledTimes(2);
		stop();
		expect(connection.open).toBe(false);
	});
});
