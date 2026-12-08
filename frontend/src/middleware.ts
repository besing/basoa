import { defineMiddleware } from "astro:middleware";

export const onRequest = defineMiddleware(async (context, next) => {
  const path = context.url.pathname;
  const backend =
    path.startsWith("/api/") ||
    path.startsWith("/admin/") ||
    path.startsWith("/static/") ||
    path === "/health/" ||
    path === "/version" ||
    /^\/outings\/\d+\/track\.gpx$/.test(path);
  if (!backend) return next();
  try {
    const target = new URL(
      path + context.url.search,
      process.env.DJANGO_INTERNAL_ORIGIN || "http://127.0.0.1:8000",
    );
    const headers = new Headers(context.request.headers);
    headers.delete("host");
    const request = new Request(target, {
      method: context.request.method,
      headers,
      body: ["GET", "HEAD"].includes(context.request.method)
        ? undefined
        : await context.request.arrayBuffer(),
      redirect: "manual",
      signal: AbortSignal.timeout(15000),
    });
    const response = await fetch(request);
    const outgoing = new Headers(response.headers);
    // fetch decodes upstream compression, so these headers no longer describe
    // the forwarded body. Let the public server frame and compress it again.
    outgoing.delete("content-encoding");
    outgoing.delete("content-length");
    const location = outgoing.get("location");
    if (location?.startsWith(target.origin))
      outgoing.set("location", location.slice(target.origin.length) || "/");
    return new Response(response.body, {
      status: response.status,
      headers: outgoing,
    });
  } catch {
    return new Response(
      JSON.stringify({ detail: "Backend temporarily unavailable." }),
      { status: 503, headers: { "Content-Type": "application/json" } },
    );
  }
});
