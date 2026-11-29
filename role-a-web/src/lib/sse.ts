/**
 * Đọc / ghi Server-Sent Events. Dùng ở 2 nơi:
 *   - BFF đọc stream của agent B (POST /v1/chat/stream)
 *   - Trình duyệt đọc stream của BFF (POST /api/chat)
 *
 * Theo chuẩn WHATWG: dòng `event:`, `data:` (nhiều dòng data nối bằng \n), `id:`, dòng bắt đầu bằng
 * `:` là comment/ping (B gửi ping 15 giây/lần để proxy không cắt kết nối), dòng trống = kết thúc 1 event.
 * Chấp nhận \n, \r\n và \r. Chunk mạng có thể cắt ngang giữa dòng hoặc giữa ký tự UTF-8 — đã xử lý.
 */

export interface SseMessage {
  event: string;
  data: string;
  id?: string;
}

export class SseParser {
  private buf = "";
  private event = "";
  private data: string[] = [];
  private id: string | undefined;

  /** Nạp thêm text; trả các event đã hoàn chỉnh. */
  push(text: string): SseMessage[] {
    this.buf += text;
    const out: SseMessage[] = [];
    let idx: number;
    // Tách theo \r\n | \n | \r. Giữ lại phần cuối chưa có xuống dòng. \r ở cuối buffer có thể là nửa đầu của \r\n.
    while ((idx = this.nextBreak()) !== -1) {
      const line = this.buf.slice(0, idx);
      const skip = this.buf[idx] === "\r" && this.buf[idx + 1] === "\n" ? 2 : 1;
      this.buf = this.buf.slice(idx + skip);
      const msg = this.line(line);
      if (msg) out.push(msg);
    }
    return out;
  }

  /** Gọi khi stream kết thúc: phát nốt event cuối nếu thiếu dòng trống. */
  end(): SseMessage[] {
    const out: SseMessage[] = [];
    if (this.buf) {
      const msg = this.line(this.buf.replace(/\r$/, ""));
      this.buf = "";
      if (msg) out.push(msg);
    }
    const last = this.dispatch();
    if (last) out.push(last);
    return out;
  }

  private nextBreak(): number {
    for (let i = 0; i < this.buf.length; i++) {
      const c = this.buf[i];
      if (c === "\n") return i;
      if (c === "\r") return i + 1 < this.buf.length ? i : -1; // chờ xem có \n theo sau không
    }
    return -1;
  }

  private line(line: string): SseMessage | null {
    if (line === "") return this.dispatch();
    if (line.startsWith(":")) return null;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") this.event = value;
    else if (field === "data") this.data.push(value);
    else if (field === "id") this.id = value;
    return null;
  }

  private dispatch(): SseMessage | null {
    if (this.data.length === 0) {
      this.event = "";
      return null;
    }
    const msg: SseMessage = { event: this.event || "message", data: this.data.join("\n"), id: this.id };
    this.event = "";
    this.data = [];
    return msg;
  }
}

/** Đọc một ReadableStream byte thành các SseMessage. */
export async function* readSse(stream: ReadableStream<Uint8Array>): AsyncGenerator<SseMessage> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser();
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      for (const m of parser.push(decoder.decode(value, { stream: true }))) yield m;
    }
    for (const m of parser.push(decoder.decode())) yield m;
    for (const m of parser.end()) yield m;
  } finally {
    reader.releaseLock();
  }
}

/** Ghi 1 event SSE. data luôn là JSON 1 dòng nên không cần tách nhiều dòng `data:`. */
export function encodeSse(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

/** Parse data JSON an toàn; trả undefined nếu hỏng. */
export function parseJson(data: string): unknown {
  try {
    return JSON.parse(data);
  } catch {
    return undefined;
  }
}
