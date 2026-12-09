import { createMapResultCache } from "./map-result-cache";
import {
  applyRouteSliders,
  routeFilterKeys,
  routeFilters,
  routeSliderLabel,
} from "./route-filters";
import {
  compactSearchParams,
  searchPath,
  DEFAULT_RADIUS_KM,
  MADRID,
  SPAIN,
  WHOLE_COUNTRY,
} from "./search-url";
import {
  fillRoutePreviews,
  rememberRouteGeometries,
  metricIcon,
} from "./trail-previews";
import { transportBadges } from "./transport-overlay";
import {
  createNetworkBadge,
  createShapeBadge,
  routeColor,
  routeShapeBadge,
} from "./route-symbols";
const form = document.querySelector<HTMLFormElement>("[data-search]");
if (form) {
  const mapCache = createMapResultCache();
  const currentUrl = new URL(window.location.href);
  currentUrl.search = compactSearchParams(currentUrl.searchParams).toString();
  if (currentUrl.href !== window.location.href)
    history.replaceState(
      history.state,
      "",
      currentUrl.pathname + currentUrl.search + currentUrl.hash,
    );
  const input = form.querySelector<HTMLInputElement>("#location-search")!;
  const trailName = form.querySelector<HTMLInputElement>("[data-trail-name]")!;
  const nameSubmit = form.querySelector<HTMLButtonElement>(
    "[data-trail-name-submit]",
  )!;
  let activeTrailQuery =
    new URLSearchParams(location.search).get("trail_query") || "";
  const clearTrailName = () => {
    if (!activeTrailQuery && !listQuery.has("trail_query")) return;
    activeTrailQuery = "";
    void search({ clearName: true });
  };
  const searchByName = () => {
    const name = trailName.value.trim();
    if (!name) {
      clearTrailName();
      return;
    }
    if (name.length < 2) {
      trailName.setCustomValidity("Enter at least two characters.");
      trailName.reportValidity();
      trailName.setCustomValidity("");
      return;
    }
    activeTrailQuery = name;
    void search({ nameOnly: true });
  };
  trailName.addEventListener("input", () => trailName.setCustomValidity(""));
  trailName.addEventListener("search", () => {
    if (!trailName.value.trim()) clearTrailName();
  });
  nameSubmit.addEventListener("click", searchByName);
  trailName.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      searchByName();
    }
  });
  const sort = document.querySelector<HTMLSelectElement>("[data-sort]")!;
  const sortOrder =
    document.querySelector<HTMLButtonElement>("[data-sort-order]")!;
  const resultCount = document.querySelector<HTMLElement>(
    "[data-result-count]",
  )!;
  const setSortOrder = (descending: boolean) => {
    sortOrder.dataset.order = descending ? "desc" : "asc";
    sortOrder.textContent = descending ? "↓" : "↑";
    const label = descending ? "Sort ascending" : "Sort descending";
    sortOrder.setAttribute("aria-label", label);
    sortOrder.title = label;
  };
  const sortSearch = () => {
    sort.closest(".results-toolbar")?.scrollIntoView({ block: "nearest" });
    void search({ sortOnly: true });
  };
  sort.addEventListener("change", sortSearch);
  sortOrder.addEventListener("click", () => {
    const descending = sortOrder.dataset.order !== "desc";
    setSortOrder(descending);
    sortSearch();
  });
  const radius = form.querySelector<HTMLInputElement>("#radius")!;
  const output = form.querySelector<HTMLOutputElement>("output")!;
  const circular = form.querySelector<HTMLInputElement>(
    '[name="circular_only"]',
  )!;
  const transport = form.querySelector<HTMLInputElement>(
    '[name="public_transport_only"]',
  )!;
  const list = form.querySelector<HTMLElement>("[role=listbox]")!;
  const locationStatus = form.querySelector<HTMLElement>(
    "[data-location-status]",
  )!;
  const status = document.querySelector<HTMLElement>("[data-search-status]")!;
  const submit = form.querySelector<HTMLButtonElement>("[data-search-submit]")!;
  const setLoading = (loading: boolean) => {
    submit.setAttribute("aria-busy", String(loading && !activeTrailQuery));
    nameSubmit.setAttribute("aria-busy", String(loading && !!activeTrailQuery));
    resultsRoot.setAttribute("aria-busy", String(loading));
  };
  const gps = form.querySelector<HTMLButtonElement>("[data-gps]")!;
  let place = JSON.parse(form.dataset.place!);
  let confirmed = true;
  const locationDisplay = document.createElement("div");
  locationDisplay.className = "location-selected-display";
  locationDisplay.setAttribute("aria-hidden", "true");
  const inputWrapper = document.createElement("div");
  inputWrapper.className = "location-input-wrapper";
  input.before(inputWrapper);
  inputWrapper.append(input, locationDisplay);
  function showSelectedLocation() {
    locationDisplay.replaceChildren();
    const separator = input.value.lastIndexOf(" · ");
    const showProvince = confirmed && separator >= 0;
    inputWrapper.classList.toggle("has-province", showProvince);
    if (!showProvince) return;
    const province = document.createElement("span");
    province.className = "location-province";
    province.textContent = input.value.slice(separator);
    locationDisplay.append(input.value.slice(0, separator), province);
  }
  showSelectedLocation();
  let options: any[] = [];
  let active = -1;
  let suggestionVersion = 0;
  let originVersion = 0;
  let version = 0;
  let suggestTimer: ReturnType<typeof setTimeout>;
  let controller: AbortController | undefined;
  let composing = false;
  gps.hidden = false;
  const close = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  };
  const preview = (parameters: any, fit: boolean) =>
    window.dispatchEvent(
      new CustomEvent("search-preview", {
        detail: {
          center: parameters.nationwide
            ? null
            : [parameters.lon, parameters.lat],
          nationwide: Boolean(parameters.nationwide),
          radius: parameters.radius_km,
          fit,
        },
      }),
    );
  const sliders = routeFilters.flatMap(({ metric, ceiling, unit }) => {
    const range = form.querySelector<HTMLElement>(
      `[data-route-range="${metric}"]`,
    )!;
    const track = range.querySelector<HTMLElement>(".route-range-track")!;
    const [lower, upper] = [...track.querySelectorAll("input")];
    const max = Number(upper.max);
    for (const handle of [lower, upper]) {
      const output = range.querySelector<HTMLOutputElement>(
        `output[for="${handle.id}"]`,
      )!;
      handle.addEventListener("input", () => {
        handle.valueAsNumber =
          handle === lower
            ? Math.min(lower.valueAsNumber, upper.valueAsNumber, ceiling)
            : Math.max(upper.valueAsNumber, lower.valueAsNumber);
        const value = handle.valueAsNumber;
        const label = routeSliderLabel(value, ceiling, unit);
        output.value = label;
        handle.setAttribute(
          "aria-valuetext",
          value === max ? `Unlimited, over ${ceiling} ${unit}` : label,
        );
        track.style.setProperty(
          "--range-start",
          `${(100 * lower.valueAsNumber) / max}%`,
        );
        track.style.setProperty(
          "--range-end",
          `${(100 * upper.valueAsNumber) / max}%`,
        );
      });
    }
    return [lower, upper];
  });
  const routeLimits = () =>
    new URLSearchParams(sliders.map((slider) => [slider.name, slider.value]));
  const filterState = () =>
    JSON.stringify([
      place.id || [Number(place.latitude), Number(place.longitude)],
      radius.value,
      transport.checked,
      circular.checked,
      ...sliders.map((slider) => slider.value),
    ]);
  let appliedFilters = filterState();
  const updatePending = () =>
    submit.toggleAttribute("data-pending", filterState() !== appliedFilters);
  for (const control of [radius, transport, circular, ...sliders])
    control.addEventListener("input", updatePending);
  function url(page = 1) {
    const params = new URLSearchParams({
      radius: radius.value,
      public_transport_only: String(transport.checked),
      circular_only: String(circular.checked),
      page: String(page),
      sort: sort.value,
      order: sortOrder.dataset.order || "asc",
    });
    applyRouteSliders(routeLimits(), params);
    if (place.country) params.set("radius", String(WHOLE_COUNTRY));
    else if (place.id) params.set("location", place.id);
    else {
      params.set("origin", place.source || "gps");
      params.set("latitude", String(place.latitude));
      params.set("longitude", String(place.longitude));
    }
    if (activeTrailQuery) params.set("trail_query", activeTrailQuery);
    return searchPath(params);
  }
  const resultsRoot = document.querySelector<HTMLElement>("[data-results]")!;
  let nextPage: number | null = Number(resultsRoot.dataset.nextPage) || null;
  let listQuery = new URLSearchParams(resultsRoot.dataset.query);
  let moreController: AbortController | undefined;
  let loadingMore = false;
  let listGeneration = 0;
  const observer = new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) void loadMore();
    },
    { rootMargin: "200px" },
  );
  function appendRoutes(ul: HTMLUListElement, records: any[]) {
    for (const x of records) {
      const li = document.createElement("li");
      const preview = document.createElement("div");
      preview.className = "trail-preview";
      preview.dataset.routePreview = String(x.id);
      if (x.source_id) preview.dataset.trailSourceId = x.source_id;
      preview.setAttribute("aria-hidden", "true");
      if (x.route_shape === "linear" || x.route_shape === "circular")
        preview.append(createShapeBadge(x.route_shape));
      const metrics = document.createElement("div");
      metrics.className = "trail-metrics";
      for (const [kind, label, value] of [
        [
          "distance",
          "Walking distance",
          `${(x.walking_distance_m / 1000).toFixed(2)} km`,
        ],
        [
          "ascent",
          "Ascent",
          x.ascent_m == null ? "Unknown" : `${x.ascent_m} m`,
        ],
        [
          "descent",
          "Descent",
          x.descent_m == null ? "Unknown" : `${x.descent_m} m`,
        ],
      ] as const) {
        const item = document.createElement("span");
        item.innerHTML = metricIcon(kind);
        const accessibleLabel = document.createElement("span");
        accessibleLabel.className = "sr-only";
        accessibleLabel.textContent = label + ": ";
        item.append(accessibleLabel, document.createTextNode(value));
        metrics.append(item);
      }
      const a = document.createElement("a");
      a.href = `/outings/${x.id}/`;
      a.textContent = x.name;
      if (x.route_code) {
        const code = document.createElement("span");
        code.className = "route-code";
        code.dataset.category = x.category;
        code.style.backgroundColor = routeColor(x.category);
        code.textContent = x.route_code;
        a.append(" ", code);
      }
      for (const network of x.networks ?? [])
        a.append(" ", createNetworkBadge(network));
      const p = document.createElement("p");
      p.className = "trail-meta";
      p.textContent = `${(x.route_distance_m / 1000).toFixed(1)} km away`;
      const tags = document.createElement("div");
      tags.className = "tags";
      tags.innerHTML =
        routeShapeBadge(x.route_shape) + transportBadges(x.public_transport);
      for (const label of [
        ...x.quality_flags,
        ...(x.notices.length ? ["Access restriction"] : []),
      ]) {
        const tag = document.createElement("span");
        tag.textContent = label;
        tags.append(tag);
      }
      li.append(preview, a, metrics);
      if (x.route_distance_m != null) li.append(p);
      li.append(tags);
      ul.append(li);
    }
    fillRoutePreviews(ul);
  }
  function setupMore() {
    observer.disconnect();
    resultsRoot.querySelector("[data-load-more]")?.remove();
    if (!nextPage) return;
    const footer = document.createElement("div");
    footer.dataset.loadMore = "";
    const message = document.createElement("p");
    message.dataset.moreStatus = "";
    message.setAttribute("role", "status");
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.loadMoreButton = "";
    button.textContent = "Load more";
    button.onclick = () => void loadMore();
    footer.append(message, button);
    resultsRoot.append(footer);
    observer.observe(footer);
  }
  async function loadMore() {
    if (!nextPage || loadingMore || !confirmed) return;
    loadingMore = true;
    const generation = listGeneration;
    const footer = resultsRoot.querySelector<HTMLElement>("[data-load-more]");
    const message = footer?.querySelector<HTMLElement>("[data-more-status]");
    const button = footer?.querySelector<HTMLButtonElement>("button");
    if (message) message.textContent = "Loading more routes…";
    if (button) button.disabled = true;
    moreController = new AbortController();
    const query = new URLSearchParams(listQuery);
    query.set("page", String(nextPage));
    query.delete("include");
    try {
      const response = await fetch("/api/v1/outings/?" + query, {
        signal: moreController.signal,
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      if (generation !== listGeneration) return;
      const ul = resultsRoot.querySelector<HTMLUListElement>(".outings")!;
      appendRoutes(ul, data.results);
      nextPage = data.next_page;
      resultCount.textContent = `${data.count} trails found.`;
      setupMore();
    } catch (error) {
      if (
        generation !== listGeneration ||
        (error instanceof DOMException && error.name === "AbortError")
      )
        return;
      observer.disconnect();
      if (message)
        message.textContent = "Could not load more routes. Please retry.";
      if (button) {
        button.disabled = false;
        button.textContent = "Retry";
      }
    } finally {
      if (generation === listGeneration) loadingMore = false;
    }
  }
  setupMore();
  async function search({
    sortOnly = false,
    clearName = false,
    nameOnly = false,
    fit = true,
  } = {}) {
    const reuseAppliedSearch = sortOnly || clearName || nameOnly;
    if (!reuseAppliedSearch && !confirmed) {
      locationStatus.textContent =
        "Select a location from the suggestions first.";
      return;
    }
    const submittedFilters = filterState();
    observer.disconnect();
    moreController?.abort();
    listGeneration++;
    loadingMore = false;
    const request = ++version;
    controller?.abort();
    controller = new AbortController();
    const signal = controller.signal;
    status.classList.add("sr-only");
    status.textContent = "Updating trails…";
    setLoading(true);
    const targetParams = reuseAppliedSearch
      ? new URLSearchParams(location.search)
      : new URL(url(), location.origin).searchParams;
    targetParams.delete("page");
    if (sortOnly || !fit) {
      const mapView = new URLSearchParams(location.search).get("map");
      if (mapView) targetParams.set("map", mapView);
    } else {
      targetParams.delete("map");
    }
    if (clearName) targetParams.delete("trail_query");
    if (nameOnly) targetParams.set("trail_query", activeTrailQuery);
    const selectedSort = clearName
      ? listQuery.get("sort") ||
        (listQuery.get("nationwide") === "true" ? "name" : "proximity")
      : sortOnly &&
          listQuery.get("nationwide") === "true" &&
          sort.value === "proximity"
        ? "name"
        : sort.value;
    targetParams.set("sort", selectedSort);
    const order =
      (clearName ? listQuery.get("order") : sortOrder.dataset.order) || "asc";
    targetParams.set("order", order);
    const target = searchPath(targetParams);
    const query = reuseAppliedSearch
      ? new URLSearchParams(listQuery)
      : new URLSearchParams({
          radius_km: place.country ? String(DEFAULT_RADIUS_KM) : radius.value,
          nationwide: String(Boolean(place.country)),
          public_transport_only: String(transport.checked),
          circular_only: String(circular.checked),
        });
    query.set("sort", selectedSort);
    query.set("order", order);
    query.set("page", "1");
    if (clearName) query.delete("trail_query");
    if (nameOnly) query.set("trail_query", activeTrailQuery);
    if (!reuseAppliedSearch) {
      applyRouteSliders(routeLimits(), query);
      if (activeTrailQuery) query.set("trail_query", activeTrailQuery);
      if (place.id) query.set("location", place.id);
      else if (!place.country) {
        query.set("lat", String(place.latitude));
        query.set("lon", String(place.longitude));
      }
    }
    const cachedMap = mapCache.get(query);
    try {
      const response = await fetch("/api/v1/outings/?" + query, {
        signal,
      });
      if (!response.ok) throw Error("Search unavailable");
      const data = await response.json();
      if (cachedMap) data.map_results = cachedMap;
      if (request !== version) return;

      const root = document.querySelector<HTMLElement>("[data-results]")!;
      root.replaceChildren();
      resultCount.textContent = `${data.count} trails found.`;
      rememberRouteGeometries(data.map_results || data.results);
      const ul = document.createElement("ul");
      ul.className = "outings";
      appendRoutes(ul, data.results);
      root.append(ul);
      if (!data.results.length) {
        const empty = document.createElement("p");
        empty.textContent = query.has("trail_query")
          ? "No trails found matching this name or ID."
          : query.get("nationwide") === "true" ||
              routeFilterKeys.some((key) => query.has(key))
            ? "No trails match these filters."
            : "No trails found within this radius.";
        root.append(empty);
      }
      listQuery = new URLSearchParams(query);
      listQuery.delete("include");
      listQuery.delete("page");
      nextPage = data.next_page;
      setupMore();
      if (location.pathname + location.search !== target)
        history.pushState(null, "", target);
      if (!sortOnly && !query.has("trail_query")) preview(data.parameters, fit);
      if (cachedMap) {
        window.dispatchEvent(
          new CustomEvent("search-results", {
            detail: { ...data, preserveView: sortOnly },
          }),
        );
      } else {
        const mapQuery = new URLSearchParams(query);
        mapQuery.delete("page");
        mapQuery.set("include", "map");
        void fetch("/api/v1/outings/?" + mapQuery, { signal })
          .then(async (response) => {
            if (!response.ok) throw Error();
            const { map_results } = await response.json();
            if (request !== version) return;
            mapCache.set(query, map_results);
            rememberRouteGeometries(map_results);
            window.dispatchEvent(
              new CustomEvent("search-results", {
                detail: { ...data, map_results, preserveView: sortOnly },
              }),
            );
          })
          .catch(() => {
            if (request === version)
              window.dispatchEvent(new Event("search-map-error"));
          });
      }
      if (!reuseAppliedSearch) appliedFilters = submittedFilters;
      status.textContent = "";
    } catch (error) {
      if (
        request !== version ||
        (error instanceof DOMException && error.name === "AbortError")
      )
        return;
      status.classList.remove("sr-only");
      status.textContent =
        "Could not update trails. Previous results are shown. ";
      const retry = document.createElement("button");
      retry.textContent = "Retry";
      retry.onclick = () => void search({ sortOnly, clearName, nameOnly, fit });
      status.append(retry);
    } finally {
      if (request === version) {
        updatePending();
        setLoading(false);
      }
    }
  }
  function updateRadiusLabel() {
    const whole = radius.valueAsNumber === WHOLE_COUNTRY;
    output.value = whole ? "Whole Country" : `${radius.value} km`;
    radius.setAttribute("aria-valuetext", output.value);
    radius
      .closest(".radius-field")
      ?.toggleAttribute("data-whole-country", whole);
  }
  function resetOriginSort(country: boolean) {
    sort.querySelector<HTMLOptionElement>(
      'option[value="proximity"]',
    )!.disabled = country;
    sort.value = country ? "name" : "proximity";
    setSortOrder(false);
  }
  function choose(p: any) {
    originVersion++;
    suggestionVersion++;
    const changed =
      place.country ||
      (p.id
        ? p.id !== place.id
        : p.latitude !== place.latitude || p.longitude !== place.longitude);
    if (place.country && !p.country && radius.valueAsNumber === WHOLE_COUNTRY) {
      radius.value = "200";
      updateRadiusLabel();
    }
    place = p;
    if (changed || p.country) resetOriginSort(Boolean(p.country));
    activeTrailQuery = "";
    confirmed = true;
    input.value = p.label;
    showSelectedLocation();
    close();
    locationStatus.textContent = "";
    updatePending();
  }
  window.addEventListener("search-map-area", (event: Event) => {
    const area = (event as CustomEvent).detail;
    originVersion++;
    suggestionVersion++;
    clearTimeout(suggestTimer);
    activeTrailQuery = "";
    place = {
      source: "map",
      label: "Map area",
      longitude: area.center[0],
      latitude: area.center[1],
    };
    confirmed = true;
    input.value = place.label;
    showSelectedLocation();
    radius.value = String(area.radius);
    updateRadiusLabel();
    resetOriginSort(false);
    close();
    locationStatus.textContent = "";
    updatePending();
    void search({ fit: false });
  });
  function drawOptions() {
    list.replaceChildren();
    options.forEach((p, i) => {
      const option = document.createElement("div");
      option.id = `location-option-${i}`;
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", String(i === active));
      option.textContent = p.label;
      option.addEventListener("pointerdown", (e) => {
        e.preventDefault();
        choose(p);
      });
      list.append(option);
    });
    list.hidden = !options.length;
    input.setAttribute("aria-expanded", String(!!options.length));
    if (active >= 0)
      input.setAttribute("aria-activedescendant", `location-option-${active}`);
  }
  const clearSelectedLocation = () => {
    if (!confirmed) return;
    input.value = "";
    input.dispatchEvent(new Event("input"));
  };
  input.addEventListener("focus", clearSelectedLocation);
  input.addEventListener("click", clearSelectedLocation);
  input.addEventListener("input", () => {
    confirmed = false;
    showSelectedLocation();
    originVersion++;
    const current = ++suggestionVersion;
    clearTimeout(suggestTimer);
    close();
    locationStatus.textContent = "";
    const q = input.value.trim();
    if (q.length < 2 || composing) return;
    suggestTimer = setTimeout(async () => {
      try {
        const response = await fetch(
          "/api/v1/locations/?q=" + encodeURIComponent(q),
        );
        if (!response.ok) throw Error();
        const data = await response.json();
        if (current !== suggestionVersion) return;
        options = data.results;
        drawOptions();
        locationStatus.textContent = options.length
          ? ""
          : "No matching places found.";
      } catch {
        if (current === suggestionVersion)
          locationStatus.textContent =
            "Location search unavailable. Try again.";
      }
    }, 300);
  });
  input.addEventListener("compositionstart", () => {
    composing = true;
  });
  input.addEventListener("compositionend", () => {
    composing = false;
    input.dispatchEvent(new Event("input"));
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      close();
      return;
    }
    if (!list.hidden && ["ArrowDown", "ArrowUp", "Enter"].includes(e.key)) {
      e.preventDefault();
      if (e.key === "Enter") {
        if (active >= 0) choose(options[active]);
      } else {
        active =
          (active + (e.key === "ArrowDown" ? 1 : -1) + options.length) %
          options.length;
        drawOptions();
      }
    }
  });
  input.addEventListener("blur", () => {
    close();
    if (!input.value.trim()) {
      input.value = place.label;
      confirmed = true;
      showSelectedLocation();
      locationStatus.textContent = "";
    }
  });
  radius.addEventListener("input", () => {
    updateRadiusLabel();
    const whole = radius.valueAsNumber === WHOLE_COUNTRY;
    const transitioned = whole !== Boolean(place.country);
    if (transitioned) choose(whole ? SPAIN : MADRID);
    preview(
      {
        nationwide: whole,
        lon: Number(place.longitude),
        lat: Number(place.latitude),
        radius_km: radius.valueAsNumber,
      },
      transitioned,
    );
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const sameOrigin = place.country
      ? listQuery.get("nationwide") === "true"
      : place.id
        ? place.id === listQuery.get("location")
        : !listQuery.has("location") &&
          Number(place.latitude) === Number(listQuery.get("lat")) &&
          Number(place.longitude) === Number(listQuery.get("lon"));
    if (
      confirmed &&
      sameOrigin &&
      !window.dispatchEvent(new Event("apply-map-area", { cancelable: true }))
    )
      return;
    activeTrailQuery = "";
    void search();
  });
  gps.addEventListener("click", async () => {
    if (!navigator.geolocation) {
      locationStatus.textContent =
        "Geolocation is unavailable in this browser.";
      return;
    }
    const current = ++originVersion;
    gps.disabled = true;
    locationStatus.textContent = "";
    gps.setAttribute("aria-busy", "true");
    navigator.geolocation.getCurrentPosition(
      async (position) => {
        try {
          await fetch("/api/v1/locations/?q=");
          const csrf =
            document.cookie
              .split("; ")
              .find((c) => c.startsWith("csrftoken="))
              ?.split("=")[1] || "";
          const response = await fetch("/api/v1/locations/reverse/", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-CSRFToken": csrf,
            },
            body: JSON.stringify({
              latitude: position.coords.latitude,
              longitude: position.coords.longitude,
            }),
          });
          const data = await response.json();
          if (!response.ok) throw Error(data.detail);
          if (current !== originVersion) return;
          delete data.id;
          choose(data);
          if (position.coords.accuracy > 1000)
            locationStatus.textContent =
              "Approximate location; accuracy exceeds 1 km.";
        } catch (error) {
          if (current === originVersion)
            locationStatus.textContent =
              error instanceof Error ? error.message : "Location unavailable.";
        } finally {
          gps.disabled = false;
          gps.setAttribute("aria-busy", "false");
        }
      },
      (error) => {
        gps.disabled = false;
        gps.setAttribute("aria-busy", "false");
        if (current === originVersion)
          locationStatus.textContent =
            error.code === 1
              ? "Location permission denied. Search for a place instead."
              : "Could not obtain your location. Try again.";
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 60000 },
    );
  });
  window.addEventListener("popstate", () => {
    location.reload();
  });
}
export {};
