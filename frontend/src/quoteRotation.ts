export function parseQuotes(text: string) {
  return text.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
}

export function nextQuotePair(index: number, count: number) {
  return (index + 2) % count;
}
