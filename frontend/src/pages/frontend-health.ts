export function GET() {
  return new Response(JSON.stringify({ frontend: "ready" }), {
    headers: { "Content-Type": "application/json" },
  });
}
