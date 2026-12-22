/**
 * What goes into `~/.hermes/config.yaml` so Hermes Agent talks to Filmarr (docs/hermes.md).
 * Kept apart from the component so the text can be tested.
 */

/** Stands for the token while it is not shown: Filmarr shows it once, right after it was made. */
export const TOKEN_PLACEHOLDER = '<TOKEN>';

/** The name of Filmarr in Hermes: its tools are called `mcp_filmarr_<name>` there. */
export const SERVER_NAME = 'filmarr';

/** Filmarr as an MCP server of the agent. `token` is only known right after it was created. */
export function mcpSnippet(address: string, token: string | null): string {
	return [
		'mcp_servers:',
		`  ${SERVER_NAME}:`,
		`    url: "${address}"`,
		'    headers:',
		`      Authorization: "Bearer ${token ?? TOKEN_PLACEHOLDER}"`
	].join('\n');
}

/** The name of a tool as the agent sees it. */
export function toolName(name: string): string {
	return `mcp_${SERVER_NAME}_${name}`;
}

/** Stands for the secret of the route while it is not shown. */
export const SECRET_PLACEHOLDER = '<SECRET>';

/**
 * The route of the reports in `~/.hermes/config.yaml`: signed like Filmarr signs
 * (`signature: generic`), the finished sentence straight into Matrix (`deliver_only`) and into
 * the agent's conversation (`mirror_to_session`), so it knows what an answer refers to.
 * `secret` is only known right after it was made.
 */
export function routeSnippet(secret: string | null): string {
	return [
		'platforms:',
		'  webhook:',
		'    enabled: true',
		'    extra:',
		'      port: 8644',
		'      routes:',
		`        ${SERVER_NAME}:`,
		`          secret: "${secret ?? SECRET_PLACEHOLDER}"`,
		'          signature: generic',
		'          deliver: matrix',
		'          deliver_only: true',
		'          mirror_to_session: true',
		'          prompt: "{text}"'
	].join('\n');
}
