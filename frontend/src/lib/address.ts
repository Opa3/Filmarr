import { page } from '$app/state';

/**
 * What the address bar asks for. The lists keep their filters in it with a shallow `goto`,
 * which leaves `page.url` at the address the page was opened with: on the way back to such an
 * entry only `page.shallow` knows the filters. Pages that write their filters this way read
 * them here, never from `page.url`.
 */
export function addressParams(): (typeof page.url)['searchParams'] {
	return (page.shallow?.url ?? page.url).searchParams;
}
