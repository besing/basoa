export async function api(path: string, request?: Request) {
  const origin = process.env.DJANGO_INTERNAL_ORIGIN || "http://127.0.0.1:8000";
  const clientIp = request?.headers.get("x-basoa-client-ip");
  const headers = clientIp ? { "x-basoa-client-ip": clientIp } : undefined;
  return fetch(new URL(path, origin), {
    headers,
    signal: AbortSignal.timeout(10000),
  });
}
