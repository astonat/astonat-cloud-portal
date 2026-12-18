export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);

  if (url.pathname.startsWith("/api/")) {
    const upstreamUrl = `https://api.astonat.cloud${url.pathname}${url.search}`;
    const headers = new Headers();
    const ct = request.headers.get("Content-Type");
    if (ct) headers.set("Content-Type", ct);
    const cookie = request.headers.get("Cookie");
    if (cookie) headers.set("Cookie", cookie);
    const jwt = request.headers.get("Cf-Access-Jwt-Assertion");
    if (jwt) headers.set("Cf-Access-Jwt-Assertion", jwt);
    if (env.CF_ACCESS_CLIENT_ID && env.CF_ACCESS_CLIENT_SECRET) {
      headers.set("CF-Access-Client-Id", env.CF_ACCESS_CLIENT_ID);
      headers.set("CF-Access-Client-Secret", env.CF_ACCESS_CLIENT_SECRET);
    }

    const init = {
      method: request.method,
      headers,
      redirect: "manual",
    };
    if (request.method !== "GET" && request.method !== "HEAD") {
      init.body = await request.arrayBuffer();
    }

    try {
      const resp = await fetch(upstreamUrl, init);
      if (resp.status === 502 || resp.status === 521 || resp.status === 522 || resp.status === 524 || resp.status === 530) {
        return new Response(
          JSON.stringify({ ok: false, pc_online: false, error: "Workstation offline" }),
          { status: 503, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } }
        );
      }
      if (resp.status >= 300 && resp.status < 400) {
        return new Response(
          JSON.stringify({ ok: false, pc_online: false, error: "Tunnel auth required" }),
          { status: 401, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } }
        );
      }
      const outHeaders = new Headers(resp.headers);
      outHeaders.set("Cache-Control", "no-store");
      return new Response(resp.body, { status: resp.status, headers: outHeaders });
    } catch {
      return new Response(
        JSON.stringify({ ok: false, pc_online: false, error: "Workstation unreachable" }),
        { status: 503, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } }
      );
    }
  }

  if (url.hostname.startsWith("portal.") && (url.pathname === "/" || url.pathname === "")) {
    return env.ASSETS.fetch(new Request(new URL("/portal.html", url.origin), request));
  }

  return env.ASSETS.fetch(request);
}
