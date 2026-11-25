import { localHour } from "../api/time";
function element(tag: string, text?: string) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
for (const section of document.querySelectorAll<HTMLElement>(
  "[data-weather]",
)) {
  const status = section.querySelector<HTMLElement>("[data-weather-status]")!;
  const content = section.querySelector<HTMLElement>("[data-weather-content]")!;
  const retry = section.querySelector<HTMLButtonElement>(
    "[data-weather-retry]",
  )!;
  async function load() {
    status.textContent = "Loading weather…";
    retry.hidden = true;
    try {
      const response = await fetch(section.dataset.weather!, {
        signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      content.replaceChildren();
      if (data.status === "unavailable") {
        status.textContent = "Forecast currently unavailable.";
        retry.hidden = false;
        return;
      }
      const forecast = data.forecast;
      status.textContent =
        (forecast.stale ? "Showing the last available forecast. " : "") +
        "Retrieved " +
        new Date(forecast.fetched_at).toLocaleString();
      const source = element("a", "Weather by Open-Meteo") as HTMLAnchorElement;
      source.href = "https://open-meteo.com/";
      content.append(source);
      const columns = element("div");
      columns.className = "weather-locations";
      for (const location of forecast.locations) {
        const column = element("section");
        column.className = "weather-location";
        column.append(
          element("h3", location.label),
          element(
            "p",
            Math.round(location.elevation) +
              " m · " +
              location.latitude.toFixed(5) +
              ", " +
              location.longitude.toFixed(5) +
              " · " +
              location.timezone,
          ),
        );
        for (const day of location.days) {
          const details = element("details");
          details.className = "weather-day";
          details.append(
            element(
              "summary",
              day.date +
                " · " +
                (day.low ?? "—") +
                " to " +
                (day.high ?? "—") +
                " °C",
            ),
          );
          details.append(
            element(
              "p",
              "Precipitation chance " +
                (day.rain_chance ?? "—") +
                "% · Rain " +
                (day.rain_mm ?? "—") +
                " mm · Gusts " +
                (day.gusts ?? "—") +
                " km/h",
            ),
          );
          const scroll = element("div");
          scroll.className = "hourly-scroll";
          scroll.tabIndex = 0;
          scroll.setAttribute("role", "region");
          scroll.setAttribute(
            "aria-label",
            location.label + " hourly weather " + day.date,
          );
          const table = element("table");
          table.className = "hourly-weather";
          table.append(element("caption", "Hourly forecast · " + day.date));
          const head = element("thead");
          const headings = element("tr");
          for (const label of [
            "Time",
            "°C",
            "Precip. %",
            "Precip. mm",
            "Wind km/h",
            "Gusts km/h",
          ]) {
            const cell = element("th", label);
            cell.setAttribute("scope", "col");
            headings.append(cell);
          }
          head.append(headings);
          table.append(head);
          const body = element("tbody");
          for (const hour of day.hours) {
            const row = element("tr");
            const time = localHour(hour.time, location.timezone);
            const cell = element("th", time);
            cell.setAttribute("scope", "row");
            row.append(cell);
            for (const key of [
              "temperature",
              "rain_chance",
              "precipitation_mm",
              "wind",
              "gusts",
            ])
              row.append(element("td", String(hour[key] ?? "—")));
            body.append(row);
          }
          table.append(body);
          scroll.append(table);
          details.append(scroll);
          column.append(details);
        }
        columns.append(column);
      }
      content.append(columns);
      if (forecast.locations.length === 1)
        content.append(
          element("p", "Highest-point forecast unavailable for this track."),
        );
      if (forecast.stale) retry.hidden = false;
    } catch {
      status.textContent = "Forecast currently unavailable.";
      retry.hidden = false;
    }
  }
  retry.addEventListener("click", () => void load());
  void load();
}
