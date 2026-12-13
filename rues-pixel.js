"use strict";

window.UchiRues = (() => {
  const priority = {bridgeMajor:3, roadMajor:3, bridge:2, road:2, street:1};

  // Milieu et tangente de la partie visible d'une voie, en pixels de la carte.
  function labelPosition(path, bounds, scale, offset) {
    const screen = i => L.point(offset + (path[i] - path[i + 1]) * scale,
                                offset + (path[i] + path[i + 1]) * scale / 2);
    let previous = screen(0), total = 0;
    const segments = [];
    for (let i = 2; i < path.length; i += 2) {
      const current = screen(i);
      const clipped = L.LineUtil.clipSegment(previous, current, bounds);
      if (clipped) {
        const length = clipped[0].distanceTo(clipped[1]);
        if (length > 0) { segments.push({points:clipped, length}); total += length; }
      }
      previous = current;
    }
    let along = total / 2;
    for (const {points:[a,b], length} of segments) {
      if (along <= length) {
        const point = a.add(b.subtract(a).multiplyBy(along / length));
        let angle = Math.atan2(b.y - a.y, b.x - a.x) * 180 / Math.PI;
        if (angle > 90) angle -= 180;
        if (angle < -90) angle += 180;
        return {point, angle, length:total};
      }
      along -= length;
    }
  }

  function attach(map, tiles) {
    const labels = L.layerGroup().addTo(map);
    map.createPane("streetNames").style.zIndex = 405;
    map.getPane("streetNames").style.pointerEvents = "none";

    function draw() {
      labels.clearLayers();
      const z = map.getZoom(), data = window.UchiPixelData;
      if (z < 15.5 || !data) return;
      const bounds = map.getPixelBounds(), mid = bounds.getCenter();
      const scale = window.UchiProjection.pixelsPerMetre(z);
      const offset = 128 * 2 ** z;
      const cells = new L.Bounds();
      for (const {x,y} of [bounds.min, bounds.max, bounds.getTopRight(), bounds.getBottomLeft()]) {
        const east = (y - offset + (x - offset) / 2) / scale;
        const south = (y - offset - (x - offset) / 2) / scale;
        cells.extend(L.point(Math.floor(east / data.size), Math.floor(south / data.size)));
      }
      const candidates = [], seen = new Set();
      const cutoff = z < 16.5 ? 3 : z < 17 ? 2 : 1;
      for (let i = cells.min.x; i <= cells.max.x; i++) {
        for (let j = cells.min.y; j <= cells.max.y; j++) {
          for (const [kind,id,,paths,name] of data.detail[i + "_" + j] || []) {
            const rank = priority[kind];
            if (!name || !rank || rank < cutoff || seen.has(id)) continue;
            seen.add(id);
            for (const path of paths) {
              if (path.length < 4) continue;
              const site = labelPosition(path, bounds, scale, offset);
              const width = name.length * 6.3 + 12;
              if (site && site.length >= width * 0.85) {
                candidates.push({...site, name, rank, width, distance:site.point.distanceTo(mid)});
              }
            }
          }
        }
      }
      candidates.sort((a,b) => b.rank - a.rank || b.length - a.length || a.distance - b.distance);
      const placed = [], names = new Set();
      for (const {point, angle, name, width} of candidates) {
        if (names.has(name)) continue;
        const radians = angle * Math.PI / 180;
        const half = L.point(Math.abs(Math.cos(radians)) * width / 2 + 9, Math.abs(Math.sin(radians)) * width / 2 + 9);
        const box = L.bounds(point.subtract(half), point.add(half));
        if (!bounds.contains(box) || placed.some(other => other.intersects(box))) continue;
        const text = document.createElement("span");
        text.textContent = name;
        text.style.transform = "translate(-50%, -50%) rotate(" + angle + "deg)";
        const icon = L.divIcon({className:"pixel-street-label",html:text,iconSize:[0,0],iconAnchor:[0,0]});
        L.marker(map.unproject(point,z),{icon, pane:"streetNames", interactive:false, keyboard:false}).addTo(labels);
        names.add(name);
        placed.push(box);
      }
    }

    let frame;
    function schedule() {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(draw);
    }
    map.on("zoomend moveend resize", schedule);
    tiles.on("load", schedule);
  }
  return {attach};
})();
