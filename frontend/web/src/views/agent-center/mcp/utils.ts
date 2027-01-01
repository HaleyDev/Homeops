import type { MCPDomainInfo } from '#/api/agent-center/mcp';

const DEFAULT_MCP_PORT = '8011';

export function getMcpBaseUrl(): string {
  const configured = import.meta.env.VITE_MCP_BASE_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, '');
  }
  // MCP 由独立的 homeops-mcp 服务（8011）提供，直连该端口，不走前端页面同源或代理。
  if (typeof window !== 'undefined' && window.location?.hostname) {
    const protocol = window.location.protocol === 'https:' ? 'https:' : 'http:';
    return `${protocol}//${window.location.hostname}:${DEFAULT_MCP_PORT}`;
  }
  return `http://127.0.0.1:${DEFAULT_MCP_PORT}`;
}

export function buildMcpEndpointUrl(urlPath: string): string {
  const cleanPath = urlPath.startsWith('/') ? urlPath : `/${urlPath}`;
  return `${getMcpBaseUrl()}${cleanPath}`;
}

export function buildMcpConfig(
  domains: ReadonlyArray<Pick<MCPDomainInfo, 'domain_key' | 'url_path'>>,
  options: { apiKey?: string } = {},
): string {
  const apiKey = options.apiKey?.trim() || 'YOUR_API_KEY';
  const mcpServers: Record<
    string,
    { headers: { Authorization: string }; type: string; url: string }
  > = {};

  for (const domain of domains) {
    mcpServers[domain.domain_key] = {
      type: 'http',
      url: buildMcpEndpointUrl(domain.url_path),
      headers: {
        Authorization: `Api-Key ${apiKey}`,
      },
    };
  }

  return JSON.stringify({ mcpServers }, null, 2);
}

function copyWithExecCommand(text: string): boolean {
  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.style.position = 'fixed';
  textarea.style.opacity = '0';
  document.body.append(textarea);
  textarea.select();
  try {
    return document.execCommand('copy');
  } catch {
    return false;
  } finally {
    textarea.remove();
  }
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall back to execCommand for non-secure HTTP origins.
    }
  }
  return copyWithExecCommand(text);
}
