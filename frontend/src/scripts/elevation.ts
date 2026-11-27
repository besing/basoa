type Point = {
  distance_m: number;
  elevation_m: number;
  longitude: number;
  latitude: number;
};
for (const section of document.querySelectorAll<HTMLElement>(
  "[data-elevation]",
)) {
  const status = section.querySelector<HTMLElement>("[data-elevation-status]")!;
  const host = section.querySelector<HTMLElement>("[data-elevation-chart]")!;
  const readout = section.querySelector<HTMLOutputElement>(
    "[data-elevation-readout]",
  )!;
  const scrubber = section.querySelector<HTMLInputElement>(
    "[data-elevation-scrubber]",
  )!;
  async function load() {
    try {
      const response = await fetch(section.dataset.endpoint!, {
        signal: AbortSignal.timeout(15000),
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      const segments: Point[][] = data.segments;
      const points = segments.flat();
      if (
        data.status !== "available" ||
        points.length < 2 ||
        data.distance_m <= 0
      ) {
        status.textContent = "Elevation profile unavailable for this route.";
        return;
      }
      status.textContent = "";
      section.querySelector<HTMLElement>("[data-elevation-hint]")!.hidden =
        false;
      scrubber.hidden = false;
      scrubber.max = String(points.length - 1);
      let min = Infinity,
        max = -Infinity;
      for (const point of points) {
        min = Math.min(min, point.elevation_m);
        max = Math.max(max, point.elevation_m);
      }
      const padding = Math.max(10, (max - min) * 0.1);
      min -= padding;
      max += padding;
      const ns = "http://www.w3.org/2000/svg";
      function node(
        tag: string,
        attrs: Record<string, string | number>,
        text?: string,
      ) {
        const el = document.createElementNS(ns, tag);
        for (const [key, value] of Object.entries(attrs))
          el.setAttribute(key, String(value));
        if (text) el.textContent = text;
        return el;
      }
      let current: number | null = null;
      function draw() {
        const width = Math.max(300, host.clientWidth),
          height = 260,
          left = 58,
          right = 18,
          top = 18,
          bottom = 45;
        const x = (d: number) =>
          left + (d / data.distance_m) * (width - left - right);
        const y = (z: number) =>
          top + ((max - z) / (max - min)) * (height - top - bottom);
        const svg = node("svg", {
          viewBox: `0 0 ${width} ${height}`,
          role: "img",
          "aria-label":
            "Elevation in meters by distance along the route in kilometers",
        });
        const description = node(
          "desc",
          {},
          "Separate lines represent separate recorded track sections.",
        );
        svg.append(description);
        for (let i = 0; i <= 4; i++) {
          const z = min + ((max - min) * i) / 4,
            yy = y(z);
          svg.append(
            node("line", {
              x1: left,
              x2: width - right,
              y1: yy,
              y2: yy,
              class: "profile-grid",
            }),
          );
          svg.append(
            node(
              "text",
              { x: left - 8, y: yy + 4, "text-anchor": "end" },
              String(Math.round(z)),
            ),
          );
          const d = (data.distance_m * i) / 4;
          svg.append(
            node(
              "text",
              { x: x(d), y: height - 24, "text-anchor": "middle" },
              (d / 1000).toFixed(1),
            ),
          );
        }
        svg.append(node("text", { x: left, y: 12 }, "m"));
        svg.append(
          node(
            "text",
            { x: width - right, y: height - 5, "text-anchor": "end" },
            "km",
          ),
        );
        for (const segment of segments)
          svg.append(
            node("polyline", {
              points: segment
                .map((p) => `${x(p.distance_m)},${y(p.elevation_m)}`)
                .join(" "),
              class: "profile-line",
              fill: "none",
            }),
          );
        const guide = node("line", {
          y1: top,
          y2: height - bottom,
          class: "profile-guide",
        });
        const dot = node("circle", { r: 5, class: "profile-dot" });
        guide.setAttribute("visibility", "hidden");
        dot.setAttribute("visibility", "hidden");
        svg.append(guide, dot);
        function select(index: number) {
          current = index;
          const point = points[index];
          guide.setAttribute("x1", String(x(point.distance_m)));
          guide.setAttribute("x2", String(x(point.distance_m)));
          dot.setAttribute("cx", String(x(point.distance_m)));
          dot.setAttribute("cy", String(y(point.elevation_m)));
          guide.setAttribute("visibility", "visible");
          dot.setAttribute("visibility", "visible");
          scrubber.value = String(index);
          scrubber.setAttribute(
            "aria-valuetext",
            `${(point.distance_m / 1000).toFixed(2)} kilometers, ${Math.round(point.elevation_m)} meters elevation`,
          );
          readout.textContent = `${(point.distance_m / 1000).toFixed(2)} km · ${Math.round(point.elevation_m)} m elevation`;
          window.dispatchEvent(
            new CustomEvent("elevation-cursor", { detail: point }),
          );
        }
        svg.addEventListener("pointermove", (event) => {
          const e = event as PointerEvent;
          const rect = svg.getBoundingClientRect();
          const distance = Math.max(
            0,
            Math.min(
              data.distance_m,
              ((((e.clientX - rect.left) * width) / rect.width - left) /
                (width - left - right)) *
                data.distance_m,
            ),
          );
          let low = 0,
            high = points.length - 1;
          while (low < high) {
            const mid = (low + high) >> 1;
            if (points[mid].distance_m < distance) low = mid + 1;
            else high = mid;
          }
          if (
            low > 0 &&
            distance - points[low - 1].distance_m <
              points[low].distance_m - distance
          )
            low--;
          select(low);
        });
        svg.addEventListener("pointerleave", () => {
          current = null;
          guide.setAttribute("visibility", "hidden");
          dot.setAttribute("visibility", "hidden");
          readout.textContent = "";
          window.dispatchEvent(
            new CustomEvent("elevation-cursor", { detail: null }),
          );
        });
        scrubber.oninput = () => select(Number(scrubber.value));
        host.replaceChildren(svg);
        if (current !== null) select(current);
      }
      draw();
      const resize = new ResizeObserver(draw);
      resize.observe(host);
      window.addEventListener("pagehide", (event) => {
        if (!event.persisted) resize.disconnect();
      });
    } catch {
      status.textContent = "Could not load the elevation profile. ";
      const retry = document.createElement("button");
      retry.textContent = "Retry";
      retry.onclick = () => {
        status.textContent = "Loading elevation profile…";
        void load();
      };
      status.append(retry);
    }
  }
  void load();
}
export {};
