export async function api(path: string) {
  const origin = process.env.DJANGO_INTERNAL_ORIGIN || "http://127.0.0.1:8000";
  return fetch(new URL(path, origin), { signal: AbortSignal.timeout(10000) });
}
