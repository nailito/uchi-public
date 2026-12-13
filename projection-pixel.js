"use strict";

window.UchiProjection = (() => {
  const origin = {lat:48.8566, lng:2.3522};
  const northMetres = 111320;
  const eastMetres = northMetres * Math.cos(origin.lat * Math.PI / 180);
  const world = 360 * eastMetres;
  const detailZoom = 15;

  // Leaflet choisit le niveau de tuiles le plus proche aux zooms fractionnaires.
  const mode = zoom => Math.round(zoom) >= detailZoom ? "iso" : "plan";
  function makeCRS(relief) {
    return Object.assign({}, L.CRS.Earth, {
      code:relief ? "Uchi:Relief" : "Uchi:Plan",
      infinite:true, wrapLng:undefined,
      transformation:new L.Transformation(1 / world, 0.5, 1 / world, 0.5),
      projection:{
        project(latlng) {
          const east = (latlng.lng - origin.lng) * eastMetres;
          const south = (origin.lat - latlng.lat) * northMetres;
          return relief ? L.point(east - south, (east + south) / 2) : L.point(east, south);
        },
        unproject(point) {
          const east = relief ? point.y + point.x / 2 : point.x;
          const south = relief ? point.y - point.x / 2 : point.y;
          return L.latLng(origin.lat - south / northMetres, origin.lng + east / eastMetres);
        }
      }
    });
  }
  const projections = {plan:makeCRS(false), iso:makeCRS(true)};
  const crs = Object.assign({}, projections.plan, {
    latLngToPoint(ll,z) { return projections[mode(z)].latLngToPoint(ll,z); },
    pointToLatLng(point,z) { return projections[mode(z)].pointToLatLng(point,z); }
  });

  // Fixer la coordonnée sous le curseur, même quand les axes tournent au zoom.
  const ParisMap = L.Map.extend({
    setZoomAround(target, zoom, options) {
      const z = this._limitZoom(zoom);
      if (mode(this.getZoom()) === mode(z)) return L.Map.prototype.setZoomAround.call(this,target,z,options);
      const pointer = target instanceof L.Point ? target : this.latLngToContainerPoint(target);
      const anchor = target instanceof L.Point ? this.containerPointToLatLng(target) : target;
      const delta = pointer.subtract(this.getSize().divideBy(2));
      const center = this.unproject(this.project(anchor,z).subtract(delta),z);
      return this.setView(center,z,{zoom:options});
    }
  });

  // Paris sans ses deux bois : sur un écran étroit, ils imposent leur largeur alors qu’aucune annonce ne s’y trouve.
  // Le cadre est un peu décalé vers l’ouest pour qu’une étiquette de prix reste lisible près du bois de Boulogne.
  const builtCity = [[48.8156,2.24],[48.8156,2.415],[48.9022,2.24],[48.9022,2.415]];

  function extent(latlngs) {
    const bounds = {plan:new L.Bounds(), iso:new L.Bounds()};
    for (const point of latlngs) {
      const ll = L.latLng(point);
      bounds.plan.extend(projections.plan.latLngToPoint(ll,0));
      bounds.iso.extend(projections.iso.latLngToPoint(ll,0));
    }
    return bounds;
  }

  function fit(map, extents, padding, maxZoom = map.getMaxZoom(), animate = false) {
    const view = map.getSize();
    const snap = L.Browser.any3d ? map.options.zoomSnap : 1;
    const min = map.getMinZoom();
    let z = Math.floor(Math.min(maxZoom,map.getMaxZoom()) / snap) * snap;
    for (; z > min; z -= snap) {
      const size = extents[mode(z)].getSize().multiplyBy(2 ** z);
      if (size.x <= view.x - padding * 2 && size.y <= view.y - padding * 2) break;
    }
    const projection = mode(z);
    const center = projections[projection].pointToLatLng(extents[projection].getCenter(),0);
    return map.setView(center,z,{animate});
  }

  return {crs, ParisMap, builtCity, extent, fit, mode, detailZoom, pixelsPerMetre:z => crs.scale(z) / world};
})();
