/**
 * The address a service sends its webhooks to: the address of Filmarr as the service reaches
 * it, then `/api/hooks/<kind>`. That can be another one than the browser uses, e.g. the name
 * of the container in the same Docker network.
 */

/** Where Filmarr is, as far as the browser knows: the address from the settings, else its own. */
export function filmarrAddress(publicUrl: string | null | undefined, origin: string): string {
	return (publicUrl?.trim() || origin).replace(/\/+$/, '');
}

export function webhookUrl(address: string, path: string): string {
	return `${address.trim().replace(/\/+$/, '')}${path}`;
}

/** Starts with `http://` or `https://` and has no spaces. */
export function isAddress(value: string): boolean {
	return /^https?:\/\/\S+$/i.test(value.trim());
}
