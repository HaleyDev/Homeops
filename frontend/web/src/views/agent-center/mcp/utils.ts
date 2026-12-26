import type { MCPDomainInfo } from '#/api/agent-center/mcp';

export function buildMcpEndpointUrl(urlPath: string): string {
  const origin =
    typeof window !== 'undefined' && window.location?.origin
      ? window.location.origin
      : 'http://127.0.0.1';
  const cleanPath = urlPath.startsWith('/') ? urlPath : `/${urlPath}`;
  return `${origin}${cleanPath}`;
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
