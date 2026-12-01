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
      host.tabIndex = 0;
      host.setAttribute("role", "slider");
      host.setAttribute("aria-label", "Explore elevation profile");
      host.setAttribute("aria-valuemin", "0");
      host.setAttribute("aria-valuemax", String(points.length - 1));
      const left = 58;
      const right = 18;
      const min = 0;
      let max = 0;
      for (const point of points) max = Math.max(max, point.elevation_m);
      max += Math.max(10, max * 0.1);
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
      let pinned: number | null = null;
      function draw() {
        const width = host.clientWidth,
          height = 260,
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
              (d / 1000).toFixed(i === 4 ? 1 : 0),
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
        function select(index: number | null) {
          current = index;
          const point = points[index ?? 0];
          const distance = (point.distance_m / 1000).toFixed(2);
          const elevation = Math.round(point.elevation_m);
          const visible = index !== null;
          guide.setAttribute("x1", String(x(point.distance_m)));
          guide.setAttribute("x2", String(x(point.distance_m)));
          dot.setAttribute("cx", String(x(point.distance_m)));
          dot.setAttribute("cy", String(y(point.elevation_m)));
          guide.setAttribute("visibility", visible ? "visible" : "hidden");
          dot.setAttribute("visibility", visible ? "visible" : "hidden");
          host.setAttribute("aria-valuenow", String(index ?? 0));
          host.setAttribute(
            "aria-valuetext",
            `${distance} kilometers, ${elevation} meters elevation`,
          );
          readout.textContent = visible
            ? `${distance} km · ${elevation} m elevation`
            : "";
          window.dispatchEvent(
            new CustomEvent("elevation-cursor", {
              detail: visible ? point : null,
            }),
          );
        }
        function pointAt(clientX: number) {
          const rect = svg.getBoundingClientRect();
          const distance = Math.max(
            0,
            Math.min(
              data.distance_m,
              ((((clientX - rect.left) * width) / rect.width - left) /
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
          return low;
        }
        svg.addEventListener("pointermove", (event) => {
          const pointer = event as PointerEvent;
          if (pointer.pointerType === "mouse") select(pointAt(pointer.clientX));
        });
        svg.addEventListener("pointerleave", () => select(pinned));
        svg.addEventListener("click", (event) => {
          pinned = pointAt((event as MouseEvent).clientX);
          select(pinned);
        });
        host.onkeydown = (event) => {
          const index = pinned ?? current ?? 0;
          switch (event.key) {
            case "ArrowLeft":
            case "ArrowDown":
              pinned = Math.max(0, index - 1);
              break;
            case "ArrowRight":
            case "ArrowUp":
              pinned = Math.min(points.length - 1, index + 1);
              break;
            case "Home":
              pinned = 0;
              break;
            case "End":
              pinned = points.length - 1;
              break;
            case "Escape":
              pinned = null;
              break;
            default:
              return;
          }
          event.preventDefault();
          select(pinned);
        };
        host.replaceChildren(svg);
        select(current);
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
