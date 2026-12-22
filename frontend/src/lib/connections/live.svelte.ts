import { listConnections, type Connection } from '#lib/api/connections.ts';

/**
 * The connections, kept current while a page shows them: loaded at once, then every half
 * minute. `list` is `null` until the first answer, also when it failed.
 */
export class LiveConnections {
	list = $state<Connection[] | null>(null);
	failed = $state(false);

	/** Call in a component's `$effect`; returns the function that stops it. */
	follow(every = 30_000): () => void {
		void this.load();
		const timer = setInterval(() => void this.load(), every);
		return () => clearInterval(timer);
	}

	async load(): Promise<void> {
		try {
			this.list = await listConnections();
			this.failed = false;
		} catch {
			this.failed = true;
		}
	}
}
