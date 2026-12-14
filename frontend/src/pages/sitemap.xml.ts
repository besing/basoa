import type { APIRoute } from "astro";
import { api } from "../server/django-api";

export const GET: APIRoute = async ({ site }) => {
  try {
    const response = await api("/api/v1/trail-directory/ids/");
    if (!response.ok) throw Error("Trail directory unavailable");
    const { ids }: { ids: number[] } = await response.json();
    const urls = ids.map(
      (id) =>
        `  <url><loc>${new URL(`/outings/${id}/`, site).href}</loc></url>`,
    );
    return new Response(
      [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        ...urls,
        "</urlset>",
        "",
      ].join("\n"),
      {
        headers: {
          "Content-Type": "application/xml; charset=utf-8",
          "Cache-Control": "public, max-age=300",
        },
      },
    );
  } catch {
    return new Response("Trail sitemap temporarily unavailable.", {
      status: 503,
      headers: { "Retry-After": "60", "Cache-Control": "no-store" },
    });
  }
};
