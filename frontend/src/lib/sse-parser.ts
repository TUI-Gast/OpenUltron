export interface ParsedSSEEvent {
  event?: string;
  data: string;
}

/**
 * Parse a Fetch response as a Server-Sent Events stream.
 * Handles LF/CRLF/CR line endings, split UTF-8 chunks, multi-line data,
 * final unterminated events, and reader cleanup.
 */
export async function* readSSEEvents(response: Response): AsyncGenerator<ParsedSSEEvent> {
  if (!response.body) throw new Error('The server returned an empty response stream.');

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let eventName: string | undefined;
  let dataLines: string[] = [];

  const consumeLine = (line: string): ParsedSSEEvent | null => {
    if (line === '') {
      if (dataLines.length === 0) {
        eventName = undefined;
        return null;
      }
      const event = { event: eventName, data: dataLines.join('\n') };
      eventName = undefined;
      dataLines = [];
      return event;
    }
    if (line.startsWith(':')) return null;
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) value = value.slice(1);
    if (field === 'event') eventName = value;
    else if (field === 'data') dataLines.push(value);
    return null;
  };

  try {
    let finished = false;
    while (!finished) {
      const chunk = await reader.read();
      finished = chunk.done;
      buffer += finished ? decoder.decode() : decoder.decode(chunk.value, { stream: true });
      const events: ParsedSSEEvent[] = [];

      while (true) {
        const match = /[\r\n]/.exec(buffer);
        if (!match || (match[0] === '\r' && match.index === buffer.length - 1 && !finished)) break;
        const index = match.index;
        const delimiterLength = buffer[index] === '\r' && buffer[index + 1] === '\n' ? 2 : 1;
        const line = buffer.slice(0, index);
        buffer = buffer.slice(index + delimiterLength);
        const event = consumeLine(line);
        if (event) events.push(event);
      }

      if (finished) {
        if (buffer.length > 0) {
          const event = consumeLine(buffer);
          if (event) events.push(event);
          buffer = '';
        }
        const finalEvent = consumeLine('');
        if (finalEvent) events.push(finalEvent);
      }

      for (const event of events) yield event;
    }
  } finally {
    reader.releaseLock();
  }
}
