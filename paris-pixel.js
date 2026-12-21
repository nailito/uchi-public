"use strict";

// All artwork uses one metric frame for the whole city. Ground and markers share
// the CRS in projection-pixel.js. A tile merely crops the drawing at its own origin.
(() => {
  const TILE = 256;
  const CELL_CACHE = 40;
  const DETAIL_HEIGHT = 65;
  const VERTICAL = 1.05;
  const ORDER = ["urban", "park", "wood", "water", "stream", "path", "rail", "street", "road", "roadMajor", "bridge", "bridgeMajor"];
  const WIDTHS = {stream:3, path:2.8, rail:3.3, street:7, road:12, roadMajor:18, bridge:9, bridgeMajor:18};
  const metadata = {plan:new WeakMap(),iso:new WeakMap()};
  const sprites = new WeakMap();

  function boundsOf(feature,mode) {
    const cache = metadata[mode];
    if (cache.has(feature)) return cache.get(feature);
    let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
    for (const path of feature[3]) {
      for (let k = 0; k < path.length; k += 2) {
        const east = path[k], south = path[k+1];
        const u = mode === "plan" ? east : east - south;
        const v = mode === "plan" ? south : (east + south) / 2;
        left = Math.min(left,u); right = Math.max(right,u);
        top = Math.min(top,v); bottom = Math.max(bottom,v);
      }
    }
    const result = {left,right,top,bottom};
    cache.set(feature,result);
    return result;
  }

  function asSprite(feature) {
    if (sprites.has(feature)) return sprites.get(feature);
    const [kind,id,height,paths] = feature;
    let sprite;
    if (kind === "tree") {
      sprite = {id:String(id),size:height/2.25,position:{x:paths[0][0],y:paths[0][1]}};
    } else {
      let area = 0, centroidX = 0, centroidY = 0;
      const rings = paths.map((path,index) => {
        const ring = [];
        let area2 = 0, cx = 0, cy = 0;
        for (let k = 0; k < path.length; k += 2) {
          const x = path[k], y = path[k+1], j = (k+2) % path.length;
          const cross = x*path[j+1] - path[j]*y;
          area2 += cross; cx += (x+path[j])*cross; cy += (y+path[j+1])*cross;
          if (k === 0 || k+2 < path.length || x !== path[0] || y !== path[1]) ring.push({x,y});
        }
        if (index === 0) {
          area = Math.abs(area2) / 2;
          centroidX = area2 ? cx/(3*area2) : path[0];
          centroidY = area2 ? cy/(3*area2) : path[1];
        }
        // iso-cities uses outward normals of a positively wound outer ring.
        if ((index === 0 && area2 < 0) || (index > 0 && area2 > 0)) ring.reverse();
        return ring;
      });
      sprite = {id:String(id),height,rings,area,centroid:{x:centroidX,y:centroidY},landmark:false};
    }
    sprites.set(feature,sprite);
    return sprite;
  }

  function rgb(color) { return "rgb(" + color.join(",") + ")"; }
  function mix(a,b,part) { return a.map((v,i) => Math.round(v + (b[i]-v)*part)); }

  // Pattern sizes divide the native tile size, so ripples and vegetation
  // continue at exactly the same phase either side of a tile boundary.
  function makePattern(ctx,base,accent,kind) {
    const tile = document.createElement("canvas");
    tile.width = tile.height = 32;
    // Même mémoire que les tuiles : un motif sur le processeur graphique serait relu à chaque image.
    const brush = tile.getContext("2d",{willReadFrequently:true});
    brush.fillStyle = rgb(base); brush.fillRect(0,0,32,32);
    brush.fillStyle = rgb(accent);
    if (kind === "water") {
      for (const [x,y,w] of [[3,4,4],[20,17,3],[9,26,2]]) brush.fillRect(x,y,w,1);
    } else if (kind === "wood") {
      for (const [x,y] of [[3,5],[22,24],[14,16],[26,3],[5,27],[14,2]]) {
        brush.fillRect(x,y,3,1); brush.fillRect(x+1,y-1,1,2);
      }
    } else {
      for (const [x,y] of [[2,4],[13,15],[26,28],[5,22],[21,7],[30,16]]) brush.fillRect(x,y,1,1);
    }
    return ctx.createPattern(tile,"repeat");
  }

  function paints(ctx,theme) {
    const road = theme.road;
    const avenue = mix(road.primary,theme.walls[0],0.53);
    return {
      sky:rgb(mix(theme.sky,theme.ground[0],0.35)),
      ground:makePattern(ctx,theme.ground[0],theme.ground[1],"grain"),
      urban:makePattern(ctx,mix(theme.ground[0],theme.roofs[4],0.45),mix(theme.ground[0],theme.roofs[5],0.58),"grain"),
      park:makePattern(ctx,theme.green.park[0],theme.green.park[1],"grain"),
      wood:makePattern(ctx,theme.green.forest[0],theme.green.forest[1],"wood"),
      water:makePattern(ctx,theme.water[0],mix(theme.water[0],theme.waterShore,0.56),"water"),
      stream:rgb(theme.water[0]), path:rgb(road.footway), rail:rgb(theme.rail), street:rgb(road.residential),
      road:rgb(mix(road.secondary,theme.walls[0],0.28)), roadMajor:rgb(avenue),
      bridge:rgb(mix(road.secondary,theme.walls[0],0.4)), bridgeMajor:rgb(avenue),
      casing:rgb(theme.roadCasing)
    };
  }

  function frameFor(coords) {
    // At the two closest zooms, one artwork pixel occupies two CSS pixels.
    const ratio = coords.z >= 17 ? 2 : 1, width = TILE / ratio;
    const scale = window.UchiProjection.pixelsPerMetre(coords.z) / ratio;
    const anchor = 128 * 2 ** coords.z / ratio;
    const ox = anchor - coords.x*width, oy = anchor - coords.y*width;
    return {
      scale, width, ox, oy, zoom:coords.z, mode:window.UchiProjection.mode(coords.z),
      left:-ox/scale, right:(width-ox)/scale, top:-oy/scale, bottom:(width-oy)/scale
    };
  }

  function trace(ctx,paths,frame,closed) {
    for (const path of paths) {
      for (let k = 0; k < path.length; k += 2) {
        const east = path[k], south = path[k+1];
        const x = frame.ox + (frame.mode === "plan" ? east : east-south)*frame.scale;
        const y = frame.oy + (frame.mode === "plan" ? south : (east+south)/2)*frame.scale;
        if (k === 0) ctx.moveTo(x,y); else ctx.lineTo(x,y);
      }
      if (closed) ctx.closePath();
    }
  }

  // Transform all four tile corners back into east/south metres. Heights and
  // shadows can bring a building into view even when its footprint is off-tile.
  function cellsFor(frame,data,available) {
    const {left,right,top,bottom} = frame, margin = 30 + 2/frame.scale;
    const limits = [
      top+left/2-margin, top-right/2-margin,
      bottom+right/2+margin+DETAIL_HEIGHT*1.2, bottom-left/2+margin+DETAIL_HEIGHT*1.2
    ];
    const result = [];
    for (let i = Math.floor(Math.max(data.extent[0],limits[0])/data.size); i <= Math.floor(Math.min(data.extent[2],limits[2])/data.size); i++) {
      for (let j = Math.floor(Math.max(data.extent[1],limits[1])/data.size); j <= Math.floor(Math.min(data.extent[3],limits[3])/data.size); j++) {
        const key = i + "_" + j;
        if (available.has(key)) result.push(key);
      }
    }
    return result;
  }

  function groupVisible(frame,collections) {
    const seen = new Set(), layers = new Map(ORDER.map(k => [k,[]]));
    const scene = {buildings:[],trees:[]};
    for (const items of collections) {
      for (const f of items) {
        const [kind,id,height] = f;
        const standing = kind === "tree" || kind === "building";
        // The generator uses globally distinct ids for polygon components.
        if (seen.has(id)) continue;
        seen.add(id);
        const b = boundsOf(f,frame.mode), margin = standing ? 28 + 3/frame.scale : 16 + 2/frame.scale;
        if (b.right < frame.left-margin || b.left > frame.right+margin ||
            b.bottom < frame.top-margin || b.top > frame.bottom+margin+(standing ? height*VERTICAL*1.08 : 0)) continue;
        if (kind === "building") scene.buildings.push(asSprite(f));
        else if (kind === "tree") scene.trees.push(asSprite(f));
        else if (layers.has(kind)) layers.get(kind).push(f);
      }
    }
    return {scene,layers};
  }

  function drawGround(ctx,layers,frame,data,colors) {
    const {width,scale,zoom} = frame;
    ctx.fillStyle = colors.sky; ctx.fillRect(0,0,width,width);
    const [w,n,e,s] = data.extent;
    ctx.beginPath(); trace(ctx,[[w,n,e,n,e,s,w,s]],frame,true);
    ctx.fillStyle = colors.ground; ctx.fill();
    ctx.lineJoin = "round"; ctx.lineCap = "round";
    for (const kind of ORDER) {
      const list = layers.get(kind);
      if (!list.length) continue;
      if (Object.hasOwn(WIDTHS,kind)) {
        const min = kind === "roadMajor" || kind === "bridgeMajor" ? 1.3 : 0.65;
        const width = Math.max(min,WIDTHS[kind]*scale);
        ctx.beginPath();
        for (const f of list) trace(ctx,f[3],frame,false);
        if (kind.startsWith("bridge") || (zoom >= 15 && (kind === "roadMajor" || kind === "road"))) {
          ctx.lineWidth = width + Math.max(1,scale*1.8);
          ctx.strokeStyle = colors.casing; ctx.stroke();
        }
        ctx.lineWidth = width; ctx.strokeStyle = colors[kind]; ctx.stroke();
      } else {
        ctx.fillStyle = colors[kind];
        for (const f of list) {
          ctx.beginPath(); trace(ctx,f[3],frame,true); ctx.fill("evenodd");
        }
      }
    }
  }

  function paint(tile,coords,collections,data,themeName) {
    const frame = frameFor(coords);
    tile.width = tile.height = frame.width;
    const ctx = tile.getContext("2d",{willReadFrequently:true});
    const iso = window.UchiIsoCities, theme = iso.getTheme(themeName);
    const {scene,layers} = groupVisible(frame,collections);
    drawGround(ctx,layers,frame,data,paints(ctx,theme));
    if (scene.buildings.length || scene.trees.length) {
      const pixels = ctx.getImageData(0,0,frame.width,frame.width);
      const projector = iso.createProjector({scale:frame.scale,verticalExaggeration:VERTICAL,originX:frame.ox,originY:frame.oy});
      iso.paintTileSprites(pixels.data,frame.width,projector,scene,theme,true);
      ctx.putImageData(pixels,0,0);
    }
  }

  function createLayer(L) {
    const data = window.UchiPixelData;
    if (!data || !window.UchiIsoCities || !window.UchiProjection) throw new Error("Le fond pixel est incomplet.");
    const available = new Set(data.cells), loading = new Map(), recent = new Map();
    const gone = new WeakSet(), queue = [];
    const overview = window.UchiChargement.differe("assets/paris-pixel/overview.js",() => data.overview);
    let theme = "daylight", scheduled = false;

    function remember(key,items) {
      recent.delete(key); recent.set(key,items);
      if (recent.size > CELL_CACHE) {
        const oldest = recent.keys().next().value;
        recent.delete(oldest); delete data.detail[oldest];
      }
      return items;
    }
    function load(key) {
      if (data.detail[key]) return Promise.resolve(remember(key,data.detail[key]));
      if (loading.has(key)) return loading.get(key);
      const promise = new Promise((resolve,reject) => {
        const script = document.createElement("script");
        script.src = "assets/paris-pixel/cells/" + key + ".js";
        function finish() {
          script.remove(); loading.delete(key);
          if (Array.isArray(data.detail[key])) resolve(remember(key,data.detail[key]));
          else reject(new Error("Données du quartier indisponibles (" + key + ")."));
        }
        script.onerror = script.onload = finish;
        document.head.append(script);
      });
      loading.set(key,promise);
      return promise;
    }
    function tick() {
      scheduled = false;
      const start = performance.now();
      while (queue.length && performance.now()-start < 10) queue.shift()();
      if (queue.length) { scheduled = true; requestAnimationFrame(tick); }
    }
    function enqueue(job) {
      queue.push(job);
      if (!scheduled) { scheduled = true; requestAnimationFrame(tick); }
    }

    const Layer = L.GridLayer.extend({
      createTile(coords,done) {
        const tile = document.createElement("canvas");
        tile.style.imageRendering = "pixelated";
        tile.setAttribute("aria-hidden","true");
        tile.dataset.projection = window.UchiProjection.mode(coords.z);
        const keys = tile.dataset.projection === "iso" ? cellsFor(frameFor(coords),data,available) : [];
        const general = () => overview().then(items => [items]);
        const work = keys.length ? Promise.all(keys.map(load)).then(chunks => [...chunks,data.tall || []]) : general();
        const complete = (collections,error) => enqueue(() => {
          if (gone.has(tile)) return;
          try {
            paint(tile,coords,collections,data,theme);
            if (error) tile.dataset.pixelFallback = "true";
            done(null,tile);
          } catch (renderError) { done(renderError,tile); }
        });
        // Sans le détail, la vue générale. Sans elle non plus, un fond uni et l’avertissement.
        work.then(collections => complete(collections),
          error => general().catch(() => []).then(collections => complete(collections,error)));
        return tile;
      },
      setTheme(value) {
        if (["daylight","dusk","night"].includes(value) && value !== theme) {
          theme = value;
          if (this._map) this.redraw();
        }
        return this;
      },
      loadedFeatures() { return Array.from(recent.values()); }
    });
    const layer = new Layer({maxZoom:19,noWrap:true,keepBuffer:1,updateWhenZooming:true,
      attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> · <a href="https://github.com/RayNCooper/iso-cities" target="_blank" rel="noopener">iso-cities</a>'});
    layer.on("tileunload",event => gone.add(event.tile));
    return layer;
  }
  window.UchiPixel = Object.freeze({createLayer});
})();
