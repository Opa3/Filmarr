/**
 * The title of the page shown, for the tab of the browser. One place writes `document.title`
 * (the root layout), and a page says its title through `providePageTitle`; `PageHeader` does
 * that for every page that has one.
 */
let current = $state<string | null>(null);
let owner: object | null = null;

export const pageTitle = {
	/** `null`: no page has said its title, the tab shows the name of the app alone. */
	get current(): string | null {
		return current;
	}
};

/** Call while a component is set up: its title is the page's while the component is there. */
export function providePageTitle(title: () => string): void {
	$effect(() => {
		const token = {};
		owner = token;
		current = title();
		return () => {
			// A page that came after has its own title already: leave that alone.
			if (owner !== token) return;
			owner = null;
			current = null;
		};
	});
}
