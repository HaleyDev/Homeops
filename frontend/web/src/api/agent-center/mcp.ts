import { requestClient } from '#/api/request';

export interface MCPToolInfo {
  description: string;
  name: string;
  read_only: boolean;
}

export interface MCPDomainInfo {
  description: string;
  display_name: string;
  domain_key: string;
  tools: MCPToolInfo[];
  url_path: string;
}

export function getMCPDomainsApi() {
  return requestClient.get<MCPDomainInfo[]>('/mcp-gateway/domains/');
}
