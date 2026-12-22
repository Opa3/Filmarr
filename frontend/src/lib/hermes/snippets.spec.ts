import { describe, expect, it } from 'vitest';
import {
	mcpSnippet,
	routeSnippet,
	SECRET_PLACEHOLDER,
	TOKEN_PLACEHOLDER,
	toolName
} from './snippets.ts';

describe('mcpSnippet', () => {
	it('enters Filmarr as an MCP server of Hermes, with the token just made', () => {
		expect(mcpSnippet('https://request.example.test/mcp', 'abc123')).toBe(
			[
				'mcp_servers:',
				'  filmarr:',
				'    url: "https://request.example.test/mcp"',
				'    headers:',
				'      Authorization: "Bearer abc123"'
			].join('\n')
		);
	});

	it('leaves a placeholder while the token is not shown', () => {
		const snippet = mcpSnippet('https://request.example.test/mcp', null);

		expect(snippet).toContain(`Authorization: "Bearer ${TOKEN_PLACEHOLDER}"`);
	});
});

describe('toolName', () => {
	it('names a tool as Hermes calls it', () => {
		expect(toolName('search_media')).toBe('mcp_filmarr_search_media');
	});
});

describe('routeSnippet', () => {
	it('adds a route filmarr that delivers the finished sentence to Matrix', () => {
		expect(routeSnippet('s3cret')).toBe(
			[
				'platforms:',
				'  webhook:',
				'    enabled: true',
				'    extra:',
				'      port: 8644',
				'      routes:',
				'        filmarr:',
				'          secret: "s3cret"',
				'          signature: generic',
				'          deliver: matrix',
				'          deliver_only: true',
				'          mirror_to_session: true',
				'          prompt: "{text}"'
			].join('\n')
		);
	});

	it('leaves a placeholder while the secret is not shown', () => {
		expect(routeSnippet(null)).toContain(`secret: "${SECRET_PLACEHOLDER}"`);
	});
});
