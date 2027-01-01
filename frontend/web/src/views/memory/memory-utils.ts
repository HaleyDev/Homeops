export function getMemoryExcerpt(content: string, maxLength = 160): string {
  const plain = content
    .replace(/^\s*#\s+[^\n]*(?:\n|$)/, ' ')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/[#>*_`~|-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  if (plain.length <= maxLength) return plain;
  return `${plain.slice(0, maxLength).trimEnd()}…`;
}

export function splitVisibleTags(
  tags: string[],
  maxVisible = 3,
): { hidden: string[]; visible: string[] } {
  return {
    hidden: tags.slice(maxVisible),
    visible: tags.slice(0, maxVisible),
  };
}
