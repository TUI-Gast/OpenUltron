import { describe, expect, it } from 'vitest';
import { readSSEEvents } from './sse-parser';

function responseFromChunks(chunks: string[]): Response {
  const encoder = new TextEncoder();
  return new Response(new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  }));
}

describe('readSSEEvents', () => {
  it('parses event names and data split across chunks', async () => {
    const response = responseFromChunks(['event: message_start\r', '\ndata: {"type":"message_start"}\r\n\r\n']);
    const events = [];
    for await (const event of readSSEEvents(response)) events.push(event);
    expect(events).toEqual([{ event: 'message_start', data: '{"type":"message_start"}' }]);
  });

  it('supports multiline data and LF separators', async () => {
    const response = responseFromChunks(['data: first\ndata: second\n\n']);
    const events = [];
    for await (const event of readSSEEvents(response)) events.push(event);
    expect(events).toEqual([{ event: undefined, data: 'first\nsecond' }]);
  });

  it('flushes a final event without a trailing blank line', async () => {
    const response = responseFromChunks(['data: final chunk']);
    const events = [];
    for await (const event of readSSEEvents(response)) events.push(event);
    expect(events).toEqual([{ event: undefined, data: 'final chunk' }]);
  });

  it('ignores comments and dispatches multiple events', async () => {
    const response = responseFromChunks([': keepalive\n\ndata: one\n\ndata: two\n\n']);
    const events = [];
    for await (const event of readSSEEvents(response)) events.push(event);
    expect(events.map(event => event.data)).toEqual(['one', 'two']);
  });
});
