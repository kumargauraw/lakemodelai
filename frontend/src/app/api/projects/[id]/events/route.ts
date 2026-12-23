import { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function GET(
  req: NextRequest,
  context: { params: Promise<{ id: string }> }
) {
  const { id } = await context.params;
  const backendOrigin = process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8000";
  const upstreamUrl = `${backendOrigin}/api/projects/${encodeURIComponent(id)}/events`;

  try {
    const forwardHeaders: Record<string, string> = {
      Accept: "text/event-stream",
    };
    const cookie = req.headers.get("cookie");
    if (cookie) forwardHeaders["Cookie"] = cookie;
    const auth = req.headers.get("authorization");
    if (auth) forwardHeaders["Authorization"] = auth;

    const upstream = await fetch(upstreamUrl, {
      method: "GET",
      headers: forwardHeaders,
      cache: "no-store",
      signal: req.signal,
    });

    if (!upstream.ok || !upstream.body) {
      return new Response("SSE upstream unavailable", { status: upstream.status || 502 });
    }

    return new Response(upstream.body, {
      status: 200,
      headers: {
        "Content-Type": "text/event-stream; charset=utf-8",
        "Cache-Control": "no-cache, no-transform",
        Connection: "keep-alive",
        "X-Accel-Buffering": "no",
      },
    });
  } catch {
    return new Response("SSE connection closed", { status: 204 });
  }
}
