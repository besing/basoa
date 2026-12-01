export function transportLabel(transport: any): string {
  if (!transport?.stop_count) return "";
  const modes = transport.modes?.length
    ? transport.modes
        .map((mode: string) => mode.charAt(0).toUpperCase() + mode.slice(1))
        .join(" / ")
    : "Public transport";
  const proximity = transport.near_trailhead
    ? "near trailhead"
    : `${Math.round(transport.nearest_distance_m)} m from trail`;
  return `${modes} · ${proximity}${transport.service_verification === "unverified" ? " · service unverified" : ""}`;
}

export function transportStatus(data: any): string {
  if (!data || data.status === "not_loaded")
    return "Transport data has not been loaded yet.";
  if (data.status === "outdated")
    return "Transport data needs refreshing. No current service coverage can be assumed from this snapshot.";
  const checked = data.checked_at
    ? ` Data checked ${String(data.checked_at).slice(0, 10)}.`
    : "";
  return `Within 1 km straight-line distance of the trail. ${data.service_verification === "unverified" ? "Service has not been verified." : "Scheduled service within the previous or next 28 days."}${data.status === "partial" ? " Coverage is partial." : ""}${checked}`;
}

export function transportWebsites(
  data: any,
): { url: string; operator: string }[] {
  const links = new Map<string, { url: string; operator: string }>();
  for (const link of data?.websites || []) {
    try {
      const url = new URL(link.url);
      if (
        !["https:", "http:"].includes(url.protocol) ||
        url.username ||
        url.password
      )
        continue;
      links.set(url.href, { url: url.href, operator: link.operator || "" });
    } catch {
      /* Optional feed URLs may be missing or malformed. */
    }
  }
  return [...links.values()];
}

export function transportModeLinks(transport: any) {
  if (!transport?.stop_count) return [];
  const modes: string[] = transport.modes || [];
  if (!modes.length)
    return [{ label: "Transit", url: transportWebsites(transport)[0]?.url }];
  return modes.map((mode) => ({
    label: mode.charAt(0).toUpperCase() + mode.slice(1),
    url: transportWebsites({ websites: transport.mode_websites?.[mode] })[0]
      ?.url,
  }));
}

export function websiteLinks(data: any): HTMLElement | null {
  const links = transportWebsites(data);
  if (!links.length) return null;
  const container = document.createElement(
    links.length > 1 ? "details" : "span",
  );
  container.className = "transport-websites";
  if (links.length > 1) {
    const summary = document.createElement("summary");
    summary.textContent = "Website";
    container.append(summary);
  }
  for (const link of links) {
    const row = document.createElement("span");
    if (links.length > 1 && link.operator) row.append(`${link.operator} · `);
    const anchor = document.createElement("a");
    anchor.href = link.url;
    anchor.textContent = "Website";
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    if (link.operator)
      anchor.setAttribute("aria-label", `${link.operator} website`);
    row.append(anchor);
    container.append(row);
  }
  return container;
}
