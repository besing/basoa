function element(tag: string, text?: string) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
type ForecastDay = {
  date: string;
  low: number | null;
  high: number | null;
  rain_chance: number | null;
  rain_mm: number | null;
  snow_cm?: number | null;
  wind?: number | null;
  gusts: number | null;
  weather_code?: number | null;
};
type ForecastLocation = {
  label: string;
  elevation: number | null;
  timezone: string;
  days: ForecastDay[];
};

const dateFormat = new Intl.DateTimeFormat("en", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
const numberFormat = new Intl.NumberFormat("en", {
  maximumFractionDigits: 0,
  signDisplay: "negative",
});

function measurement(value: number | null | undefined, unit: string) {
  return value == null ? "—" : numberFormat.format(value) + unit;
}

function precipitationAmount(amount: number | null, unit: string): string {
  if (amount == null || amount <= 0) return "–";
  return `${amount < 1 ? "<1" : numberFormat.format(amount)} ${unit}`;
}

function condition(code?: number | null): [string, string] {
  switch (code) {
    case 0:
      return ["clear", "Clear"];
    case 1:
    case 2:
      return ["partly-cloudy", "Partly cloudy"];
    case 3:
      return ["overcast", "Overcast"];
    case 45:
    case 48:
      return ["fog", "Fog"];
    case 51:
    case 53:
    case 55:
      return ["drizzle", "Drizzle"];
    case 56:
    case 57:
    case 66:
    case 67:
      return ["freezing-precipitation", "Freezing precipitation"];
    case 61:
    case 63:
    case 65:
    case 80:
    case 81:
    case 82:
      return ["rain", "Rain"];
    case 71:
    case 73:
    case 75:
    case 77:
    case 85:
    case 86:
      return ["snow", "Snow"];
    case 95:
    case 96:
    case 99:
      return ["thunderstorms", "Thunderstorms"];
    default:
      return ["", "Conditions unavailable"];
  }
}

function renderWeek(view: HTMLElement, location: ForecastLocation) {
  const tiles = element("ul");
  const extraTiles = element("ul");
  tiles.className = extraTiles.className = "weather-week";
  const extended = document.createElement("details");
  extended.className = "weather-extended";
  extended.open =
    view.querySelector<HTMLDetailsElement>(".weather-extended")?.open ?? false;
  const summary = element("summary");
  const updateLabel = () => {
    summary.textContent = extended.open
      ? "Show 7 days weather"
      : "Show 14 days weather";
  };
  updateLabel();
  extended.addEventListener("toggle", updateLabel);
  extended.append(summary, extraTiles);
  const today = new Intl.DateTimeFormat("sv-SE", {
    timeZone: location.timezone,
  }).format(new Date());

  for (const [index, day] of location.days.entries()) {
    const tile = element("li");
    tile.classList.toggle("weather-today", day.date === today);
    const date = dateFormat.format(new Date(day.date + "T00:00:00Z"));
    tile.append(element("strong", day.date === today ? "Today" : date));
    const [iconName, label] = condition(day.weather_code);
    if (iconName) {
      const icon = document.createElement("img");
      icon.className = "weather-icon";
      icon.src = `/images/weather/${iconName}.svg`;
      icon.alt = "";
      icon.width = 40;
      icon.height = 40;
      tile.append(icon);
    }
    tile.append(element("span", label));
    const temperature = element("div");
    temperature.className = "weather-temperature";
    const low = element("span", `${measurement(day.low, "°")} / `);
    low.className = "weather-temperature-low";
    temperature.append(low, element("strong", measurement(day.high, "°")));
    temperature.setAttribute(
      "aria-label",
      `Low ${measurement(day.low, "°C")}, high ${measurement(day.high, "°C")}`,
    );
    tile.append(temperature);

    const metrics = element("dl");
    const rows = [
      ["Rain chance", measurement(day.rain_chance, "%")],
      ["Rain", precipitationAmount(day.rain_mm, "mm")],
      ["Wind max.", measurement(day.wind, " km/h")],
      ["Gusts max.", measurement(day.gusts, " km/h")],
    ];
    if (day.snow_cm != null && day.snow_cm > 0)
      rows.push(["Snow", precipitationAmount(day.snow_cm, "cm")]);
    for (const [name, value] of rows) {
      const row = element("div");
      row.append(element("dt", name), element("dd", value));
      metrics.append(row);
    }
    tile.append(metrics);

    (index < 7 ? tiles : extraTiles).append(tile);
  }
  view.replaceChildren(
    tiles,
    ...(extraTiles.childElementCount ? [extended] : []),
  );
  if (!location.days.length)
    view.replaceChildren(
      element("p", "Forecast currently unavailable for this location."),
    );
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
        new Date(forecast.fetched_at).toLocaleString(undefined, {
          year: "numeric",
          month: "numeric",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
          hourCycle: "h23",
        });
      const picker = element("div");
      picker.className = "weather-picker";
      picker.setAttribute("role", "group");
      picker.setAttribute("aria-label", "Forecast location");
      const view = element("div");
      const locations: ForecastLocation[] = forecast.locations;
      const buttons = locations.map((location, index) => {
        const elevation =
          location.elevation == null
            ? ""
            : ` · ${Math.round(location.elevation)} m`;
        const button = element("button", location.label + elevation);
        button.setAttribute("type", "button");
        button.setAttribute("aria-pressed", String(index === 0));
        button.addEventListener("click", () => {
          buttons.forEach((option, i) =>
            option.setAttribute("aria-pressed", String(i === index)),
          );
          renderWeek(view, location);
        });
        picker.append(button);
        return button;
      });
      if (locations.length) {
        if (locations.length > 1) content.append(picker);
        content.append(view);
        renderWeek(view, locations[0]);
      }
      const source = document.createElement("a");
      source.className = "weather-attribution";
      source.href = "https://open-meteo.com/";
      source.textContent = "Weather by Open-Meteo";
      content.append(source);
      if (forecast.stale) retry.hidden = false;
    } catch {
      status.textContent = "Forecast currently unavailable.";
      retry.hidden = false;
    }
  }
  retry.addEventListener("click", () => void load());
  void load();
}
