/** Normalise Frappe error responses into { code, message, status }. Shared by server code. */

const STATUS_CODES: Record<number, string> = {
  400: "bad_request",
  401: "unauthenticated",
  403: "forbidden",
  404: "not_found",
  409: "conflict",
  410: "expired",
  417: "validation_error",
  422: "validation_error",
  429: "rate_limited",
};

function stripHtml(text: string): string {
  return text.replace(/<[^>]*>/g, "").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&").trim();
}

export function parseFrappeError(status: number, body: unknown): { code: string; message: string; status: number } {
  const normalisedStatus = status === 417 ? 422 : status;
  let message = "Something went wrong. Please try again.";
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    if (typeof b._server_messages === "string") {
      try {
        const messages = JSON.parse(b._server_messages) as string[];
        const first = messages.length ? JSON.parse(messages[0]) : null;
        if (first?.message) message = stripHtml(String(first.message));
      } catch {
        /* keep default */
      }
    } else if (typeof b.message === "string" && b.message) {
      message = stripHtml(b.message);
    } else if (typeof b.exception === "string") {
      message = stripHtml(b.exception.split(":").slice(1).join(":") || message);
    }
  }
  const generic = message === "Something went wrong. Please try again.";
  if (status === 429) message = "Too many requests. Please wait a moment and try again.";
  else if (status === 401 && generic) message = "Your session has expired. Please log in again.";
  else if (status === 403 && generic) message = "You don't have access to this.";
  else if (status === 404 && generic) message = "Not found.";
  return { code: STATUS_CODES[status] ?? "server_error", message, status: normalisedStatus };
}
