"use strict";

(() => {
  const $ = id => document.getElementById(id);
  const H = window.UchiLogements;
  const casanea = window.CATALOGUE;
  const colocs = window.UchiColocs;
  const catalogue = Array.isArray(casanea?.listings) ? casanea : {listings:[]};
  const geo = window.GEO_PARIS;
  const collections = {casanea:catalogue,colocs};
  const relevesDisponibles = Object.values(collections).filter(data => data?.asOf);
  if (!relevesDisponibles.length && geo && window.L && H && window.UchiProjection) {
    $("result-count").textContent = "Aucune annonce pour l’instant";
    $("cards").textContent = "Préparez la démo avant d’ouvrir la carte.";
    document.body.classList.add("mobile-results");
    $("mobile-toggle").hidden = true;
    return;
  }
  if (!relevesDisponibles.length || !geo || !window.L || !H || !window.UchiProjection || !window.UchiChargement) {
    $("result-count").textContent = "Carte indisponible";
    $("cards").textContent = "Vérifie que les fichiers de la carte se trouvent ensemble dans le dossier uchi.";
    return;
  }
  const extraListings = Array.isArray(colocs?.listings) ? colocs.listings : [];
  const {listings,tracking,newIds,loaded:releves} = H.assemble(collections);
  const sourceVerification = window.UchiVerificationSource.create();
  const metro = H.metroIndex(geo.stations);
  const loadWalking = window.UchiChargement.differe("assets/marche-metro.js",() => window.UchiMarcheMetroData);
  let walkingPending = false, walkingFailed = false;
  const fmtDate = new Intl.DateTimeFormat("fr-FR", {day:"numeric", month:"long", year:"numeric"});
  const snapshot = catalogue.asOf && fmtDate.format(new Date(catalogue.asOf.slice(0,10) + "T12:00:00"));
  const iso = window.UchiProjection;
  const map = new iso.ParisMap("map", {crs:iso.crs, zoomControl:false, minZoom:10, maxZoom:19, zoomSnap:0.25,
    zoomDelta:1, preferCanvas:false, zoomAnimation:false, fadeAnimation:false});
  const mapStage = document.querySelector(".map-stage");
  const north = mapStage.querySelector(".north-key");
  function updateOrientation() {
    const projection = iso.mode(map.getZoom());
    if (mapStage.dataset.projection === projection) return;
    mapStage.dataset.projection = projection;
    north.title = projection === "plan" ? "Nord en haut" : "Nord vers le haut à droite";
    north.setAttribute("aria-label",north.title);
  }
  map.on("zoom",updateOrientation);
  const districts = geo.districts.map(d => {
    const polygons = d.geometry.type === "MultiPolygon" ? d.geometry.coordinates : [d.geometry.coordinates];
    const outline = polygons.flatMap(polygon => polygon[0].map(([lon,lat]) => [lat,lon]));
    return {d, extent:iso.extent(outline)};
  });
  const paris = {plan:new L.Bounds(), iso:new L.Bounds()};
  for (const {extent} of districts) {
    paris.plan.extend(extent.plan);
    paris.iso.extend(extent.iso);
  }
  const cityZoom = iso.detailZoom - 1;
  const onPhone = window.matchMedia("(max-width:760px)");
  const builtCity = iso.extent(iso.builtCity);
  const fitParis = () => iso.fit(map,onPhone.matches ? builtCity : paris,onPhone.matches ? 10 : 18,cityZoom);
  fitParis();
  updateOrientation();
  map.attributionControl.setPrefix(false);
  map.attributionControl.addAttribution('<a href="https://opendata.paris.fr/explore/dataset/arrondissements/" target="_blank" rel="noopener">Ville de Paris (ODbL)</a>');
  if (window.UchiPixel && window.UchiPixelData && window.UchiIsoCities) {
    const pixel = window.UchiPixel.createLayer(L);
    const failedTiles = new Set();
    pixel.on("tileload tileunload tileerror", event => {
      if (event.type === "tileerror" || (event.type === "tileload" && event.tile.dataset.pixelFallback)) {
        failedTiles.add(event.tile);
      } else {
        failedTiles.delete(event.tile);
      }
      $("tile-notice").hidden = !failedTiles.size;
    });
    if (window.UchiAmbiance && window.SunCalc) window.UchiAmbiance.bind(theme => pixel.setTheme(theme));
    else $("ambiance").disabled = true;
    pixel.addTo(map);
    window.UchiRues?.attach(map,pixel);
  } else {
    $("tile-notice").hidden = false;
    $("ambiance").disabled = true;
  }
  const boundaries = districts.map(({d,extent}) => {
    const shape = L.geoJSON(d.geometry, {interactive:false, style:{color:"#647c68", weight:1.2, opacity:.48, dashArray:"3 4", fill:true, fillColor:"#eaf0dd", fillOpacity:.045}}).addTo(map);
    return {d, shape, extent};
  });
  // Une couche de libellés reste lisible même sans connexion au fond de rues.
  const districtLabels = L.layerGroup();
  for (const d of geo.districts) {
    L.tooltip({permanent:true, direction:"center", className:"district-label", interactive:false})
      .setLatLng([d.lat,d.lon]).setContent(H.ordinal(d.number)).addTo(districtLabels);
  }
  districtLabels.addTo(map);
  map.createPane("stations");
  map.getPane("stations").style.zIndex = 510;
  const stations = L.layerGroup();
  const pins = L.layerGroup().addTo(map);
  let matches = [], withoutWalk = [], walkMissingCount = 0, hiddenWalk = [], walkHiddenCount = 0, unconfirmed = [], unconfirmedCount = 0, unknownArea = [], unknownAreaCount = 0, setAside = {}, setAsideCount = {}, visibleZone = false, zoneFrame = 0;
  let reviewName = null, reviewZone = null, reviewCriteria = null;
  let filtered = [], shown = [], activeGroup = null, chosen = null, pageSize = 35, source = "";
  let activeStations = null, activeFrame = 0;
  const conditions = {...H.defaultConditions};
  const conditionReasons = {
    paidAccess:"le texte dit qu’un abonnement est nécessaire pour candidater",
    leaseAccess:"le bail exclut la résidence principale",
    staleAccess:"Casanea n’a plus revu l’annonce chez son diffuseur depuis au moins 30 jours",
  };
  const counts = new Map();
  for (const item of listings) counts.set(item.source,(counts.get(item.source) || 0) + 1);
  const sources = [...counts.keys()].sort((a,b) => counts.get(b) - counts.get(a));
  const number = H.number;
  function el(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined) node.textContent = value;
    return node;
  }
  function link(label, target, cls) {
    const anchor = el("a",cls,label);
    anchor.href = target;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    return anchor;
  }
  function settings() {
    return {district:$("district").value,kind:$("kind").value,rooms:$("rooms").value,budget:$("budget").value,
      strictBudget:$("strict-budget").checked,area:$("area").value,privateArea:$("private-area").checked,
      ...metroChoix.read(),newOnly:$("new-only").checked,maxAge:$("max-age").value,...conditions,source,advertiserType:$("advertiserType").value};
  }
  for (const d of geo.districts) $("district").add(new Option("Paris " + H.ordinal(d.number),d.number));
  const metroChoix = window.UchiMetroChoix.bind(metro,criteriaChanged);
  $("snapshot").textContent = catalogue.demo ? "Démonstration · annonces fictives" : snapshot ? "Relevé Casanea du " + snapshot :
    "Relevé du " + fmtDate.format(new Date(relevesDisponibles[0].asOf + "T12:00:00"));

  function details(item) {
    const areas = [];
    if (item.privateArea != null) areas.push(number(item.privateArea) + " m² privatifs");
    if (item.totalArea != null) areas.push(number(item.totalArea) + " m² au total");
    if (!areas.length && item.area != null) areas.push(number(item.area) + " m² publiés");
    areas.push(H.roomLabel(item));
    if (item.furnished === true) areas.push("Meublé");
    return areas.join(" · ");
  }
  function label(item) {
    return (H.types[item.type] || "Location") + " · " + H.location(item);
  }
  function appendRent(container, item, headlineTag, headlineClass) {
    const rent = H.rent(item);
    const price = H.priceLabel(item);
    const headline = el(headlineTag,headlineClass,price.amount);
    if (price.period) headline.append(el("span","per-month",price.period));
    container.append(headline);
    if (rent.amount != null) container.append(el("div","listing-meta",H.rentLabel(rent)));
    if (item.priceNote) container.append(el("div","listing-meta",item.priceNote));
    const breakdown = H.rentBreakdown(item);
    if (breakdown) container.append(el("div","listing-meta",breakdown));
    const drop = H.rentDropLabel(item,catalogue.tracking?.rentDrops?.[item.id]);
    if (drop) container.append(el("div","listing-meta listing-rent-drop",drop));
  }
  function metroNote(item) {
    const choice = metroChoix.read();
    const {lines,station,metroMode} = choice;
    const walking = metroMode === "walk";
    const nearest = walking ? metro.walk(item,lines,station) : metro.nearest(item,lines,station);
    if (walking && !nearest) {
      const {status,range} = H.walkMatch(item,choice,metro);
      if (!range) return "Temps à pied indisponible pour le métro choisi";
      const served = range.lines.filter(line => !lines.length || lines.includes(line));
      return "Métro " + range.station.name + " · " + (served.length > 1 ? "lignes " : "ligne ") + served.join(", ") +
        " au plus près · " + H.walkRangeLabel(range) + " · " + H.streetNote(item) +
        (status === "possible" ? " · à confirmer" : "");
    }
    if (!nearest) return "";
    const served = (walking ? nearest.lines : nearest.station.lines).filter(line => !lines.length || lines.includes(line));
    const routes = (served.length > 1 ? "lignes " : "ligne ") + served.join(", ");
    const name = "Métro " + nearest.station.name + " · " + routes;
    if (walking) return name + " · " + nearest.entrance + " · " + number(Math.round(nearest.minutes * 10) / 10) + " min à pied";
    const metres = Math.round(nearest.metres / 10) * 10;
    const radius = metres >= 1000 ? number(Math.round(metres / 100)/10) + " km" : (metres < 10 ? "< 10" : metres) + " m";
    return name + " · " + radius + " à vol d’oiseau";
  }
  function conditionNotes(item) {
    return H.conditionNotes(item).map(({label,quote}) => {
      const box = el("div","listing-meta listing-condition");
      box.append(el("strong",null,label)," ",el("q",null,quote));
      return box;
    });
  }
  function ageNotes(item) {
    return H.ageNotes(item).map(({text,strong,title}) => {
      const note = el("div","listing-meta listing-age" + (strong ? " is-old" : ""),text);
      if (title) note.title = title;
      return note;
    });
  }
  function listingActions(item) {
    const actions=el("div","listing-actions");
    actions.append(personnel.favoriteButton(item),personnel.hideButton(item));
    return actions;
  }
  const typeGlyph = key => {
    const glyph = el("i","type-glyph type-" + key);
    glyph.setAttribute("aria-hidden","true");
    return glyph;
  };
  function typeBadge(item) {
    const badge = el("span","type-badge");
    badge.append(typeGlyph(H.familyOf(item)),H.familyLabel(item));
    return badge;
  }
  function advertButton(item) {
    const {url,place} = H.advert(item);
    const target = window.UchiSelectionLocale.webLink(url);
    if (!target) return "";
    const button = link("Voir l’annonce",target,"advert-button");
    button.append(" ",el("span",null,place));
    return button;
  }
  function popupContent(item) {
    const box = el("div");
    box.append(typeBadge(item));
    appendRent(box,item,"strong");
    box.append(el("div",null,H.location(item)),advertButton(item));
    if (item.title) box.append(el("div","popup-title",item.title));
    if (details(item)) box.append(el("div",null,details(item)));
    box.append(el("div","listing-meta",H.advertiserLine(item)),...ageNotes(item),...conditionNotes(item));
    box.append(el("div","availability",H.locationLabel(item)));
    const stationInfo = metroNote(item);
    if (stationInfo) box.append(el("div",null,stationInfo));
    box.append(sourceVerification(item));
    if (!item.origin && !H.advert(item).casaneaOnly) box.append(link("Fiche Casanea",item.url,"casanea-link"));
    box.append(listingActions(item));
    return box;
  }

  const pinElements = new Map();
  let popup = null, popupOrigin = null;
  function showListOnPhone() {
    if (!onPhone.matches) return;
    document.body.classList.add("mobile-results");
    $("mobile-toggle").textContent = "Voir la carte";
  }
  function focusList(index = 0) {
    const names = $("cards").querySelectorAll(".listing-name");
    const target = names[Math.min(index,names.length - 1)];
    // Une annonce sans position a un titre simple : ses actions restent atteignables.
    (target?.matches("button") ? target : target?.closest(".listing").querySelector("button,a") || $("sort")).focus();
  }
  // Les cartes et les épingles sont redessinées : l’origine de la fiche est retrouvée par son identifiant.
  function returnFocus() {
    if (!popupOrigin) return;
    const {id,fromPin} = popupOrigin;
    popupOrigin = null;
    if (fromPin) { (pinElements.get(id) || $("map")).focus(); return; }
    showListOnPhone();
    const card = [...$("cards").children].find(node => node.dataset.id === id);
    if (card) card.querySelector(".listing-name").focus(); else focusList();
  }
  map.on("popupopen",event => {
    mapStage.classList.add("fiche-ouverte");
    const close = event.popup.getElement().querySelector(".leaflet-popup-close-button");
    close?.setAttribute("aria-label","Fermer la fiche");
    close?.addEventListener("click",click => { if (!click.detail) returnFocus(); });
  });
  map.on("popupclose",() => mapStage.classList.remove("fiche-ouverte"));

  function showMapOnPhone() {
    document.body.classList.remove("mobile-results");
    $("mobile-toggle").textContent = "Voir la liste";
    map.invalidateSize({pan:false});
  }
  let addressMarker;
  const addressSearch = window.UchiRechercheAdresse?.bind({
    onSelect(result) {
      showMapOnPhone();
      activeGroup = null; chosen = null; pageSize = 35;
      map.closePopup();
      const location = [result.lat,result.lon];
      map.setView(location,result.kind === "address" ? 17 : 16,{animate:false});
      addressMarker?.remove();
      const icon = L.divIcon({className:"address-pin",iconSize:[24,32],iconAnchor:[12,32],html:""});
      addressMarker = L.marker(location,{icon,title:result.label,alt:result.label,zIndexOffset:10000})
        .bindTooltip(el("span",null,result.label),{direction:"top",offset:[0,-29]}).addTo(map);
      refreshZone(); renderList(); drawPins();
    },
    onClear() { addressMarker?.remove(); addressMarker = null; }
  });
  function fiche(item) {
    const content = popupContent(item);
    content.append(pileBar(item));
    content.className = "fiche-carte";
    content.tabIndex = -1;
    content.setAttribute("role","group");
    content.setAttribute("aria-label","Fiche · " + label(item));
    return content;
  }
  // Plusieurs annonces au même point : on passe de l’une à l’autre sans quitter la carte.
  function pileBar(item) {
    const pile = H.pile(shown,item);
    if (!pile) return "";
    const total = pile.items.length;
    const step = (name,glyph,text,target) => {
      const button = el("button","pile-" + name,glyph);
      button.type = "button";
      button.title = text;
      button.setAttribute("aria-label",text + " (" + (pile.items.indexOf(target) + 1) + " sur " + total + ")");
      button.addEventListener("click",() => browsePile(target,name));
      // Le bouton quitte la page pendant le clic : sans cette marque, Leaflet croit à un clic sur la carte et ferme la fiche.
      L.DomEvent.disableClickPropagation(button);
      return button;
    };
    const bar = el("div","pile");
    bar.append(step("previous","‹","Annonce précédente au même point",pile.previous),
      el("strong",null,number(pile.index + 1) + " sur " + number(total) + " au même point"),
      step("next","›","Annonce suivante au même point",pile.next),el("span","pile-note",pile.note));
    return bar;
  }
  function browsePile(item, direction) {
    chosen = item.id;
    let listed = false;
    for (const card of $("cards").children) {
      const current = card.dataset.id === chosen;
      card.classList.toggle("is-selected",current);
      if (current) { listed = true; card.scrollIntoView({block:"nearest"}); }
    }
    const content = fiche(item);
    popup.setContent(content);
    content.parentElement.scrollTop = 0;
    // En fermant, le clavier revient à cette annonce, ou à celle de départ si la liste ne l’affiche pas encore.
    if (listed || popupOrigin.fromPin) popupOrigin = {...popupOrigin,id:item.id};
    drawPins();
    content.querySelector(".pile-" + direction)?.focus({preventScroll:true});
  }
  function openItem(item, {fromPin = false,keyboard = false} = {}) {
    chosen = item.id;
    for (const card of $("cards").children) card.classList.toggle("is-selected",card.dataset.id === chosen);
    if (!H.mapped(item)) return;
    showMapOnPhone();
    map.setView([item.lat,item.lon], Math.max(item.exact ? 17 : 15,map.getZoom()), {animate:false});
    const content = fiche(item);
    // Sur téléphone, la marge basse réserve la place du bouton « Voir la liste ».
    const bottom = onPhone.matches ? 72 : 22;
    popup = L.popup({maxWidth:280,autoPanPaddingTopLeft:[22,22],autoPanPaddingBottomRight:[22,bottom],
      ...(onPhone.matches && {maxHeight:Math.max(160,map.getSize().y - bottom - 75)})})
      .setLatLng([item.lat,item.lon]).setContent(content).openOn(map);
    popupOrigin = {id:item.id,fromPin};
    drawPins();
    if (keyboard) content.focus({preventScroll:true});
  }
  function card(item) {
    const row = el("article","listing" + (chosen === item.id ? " is-selected" : ""));
    row.dataset.id = item.id;
    const body = el("div","listing-body");
    body.append(typeBadge(item));
    appendRent(body,item,"div","listing-price");
    const title = el(H.mapped(item) ? "button":"span","listing-name",H.location(item));
    if (H.mapped(item)) {
      title.type = "button";
      title.title = "Situer cette annonce sur la carte";
      title.setAttribute("aria-label",H.location(item) + " · " + H.familyLabel(item) + ", situer sur la carte");
      title.addEventListener("click",event => openItem(item,{keyboard:!event.detail}));
    }
    body.append(title);
    if (item.title) body.append(el("span","advert-title",item.title));
    if (details(item)) body.append(el("span","listing-meta",details(item)));
    if (H.mapped(item) && item.locationPrecision) body.append(el("span","listing-meta",H.locationLabel(item)));
    if (!H.mapped(item)) body.append(el("span","listing-meta","Position non communiquée"));
    else {
      const choice = metroChoix.read();
      const possible = choice.metroMode === "walk" && H.walkMatch(item,choice,metro).status === "possible";
      const text = (item.exact ? "" : "Point approximatif · ") + metroNote(item);
      const note = el("span","listing-meta",possible ? text.replace(/ · à confirmer$/,"") : text);
      if (possible) note.prepend(el("strong","listing-confirm","Temps de marche à confirmer"));
      body.append(note);
    }
    body.append(el("span","listing-meta",H.advertiserLine(item)),...ageNotes(item),...conditionNotes(item));
    body.append(advertButton(item),sourceVerification(item));
    const provenance = el("div","provenance");
    if (!item.origin && !H.advert(item).casaneaOnly) provenance.append(link("Fiche Casanea",item.url,"casanea-link"));
    body.append(provenance,listingActions(item));
    row.append(body);
    if (item.image) {
      const {url,place} = H.advert(item);
      const thumb = link("",url,"place-action");
      thumb.setAttribute("aria-label","Voir l’annonce " + place);
      // La photo double le bouton : le clavier ne passe qu’une fois par l’annonce.
      thumb.tabIndex = -1;
      const image = el("img","thumbnail");
      image.loading = "lazy"; image.decoding = "async"; image.referrerPolicy = "no-referrer"; image.alt = "";
      image.addEventListener("error",() => thumb.remove(),{once:true});
      image.src = item.image;
      thumb.append(image); row.append(thumb);
    }
    return row;
  }
  // Chaque ligne explique un critère qui change la sélection et porte l’action correspondante.
  function precisionLine(key, text, action, checkbox, checked) {
    return actionLine(key,text,action ? [[action,() => { $(checkbox).checked = checked; }]] : []);
  }
  function actionLine(key, text, actions) {
    const line = el("p",null,text);
    for (const [action,apply] of actions) {
      const button = el("button",null,action);
      button.type = "button"; button.dataset.key = key;
      button.addEventListener("click",() => {
        apply();
        criteriaChanged();
        // La liste est redessinée à l’image suivante : le clavier reste sur la même ligne.
        requestAnimationFrame(() => ($("result-precision").querySelector('[data-key="' + key + '"]') || $("sort")).focus());
      });
      line.append(" ",button);
    }
    return line;
  }
  function renderPrecision(state) {
    const lines = [], walking = state.metroMode === "walk";
    const plural = (count, one, many) => number(count) + " " + (count === 1 ? one : many);
    if (state.budget !== "") {
      const {confirmed,toCheck} = H.budgetSplit(shown);
      const total = plural(confirmed,"total charges comprises confirmé","totaux charges comprises confirmés");
      if (state.strictBudget) {
        lines.push(precisionLine("budget",total + ".",
          unconfirmedCount && "Voir aussi " + plural(unconfirmedCount,"loyer aux charges à vérifier","loyers aux charges à vérifier"),"strict-budget",false));
      } else if (shown.length) {
        lines.push(precisionLine("budget",total + " · " + number(toCheck) + " avec charges à vérifier.",
          confirmed && toCheck && "Voir seulement les charges confirmées","strict-budget",true));
      }
    }
    if (unknownAreaCount) {
      lines.push(precisionLine("surface",plural(unknownAreaCount,"chambre écartée, sa surface n’est pas précisée.","chambres écartées, leur surface n’est pas précisée.")));
    }
    if (walking && !metro.hasWalkingData()) {
      lines.push(actionLine("metro","Les temps à pied n’ont pas pu être chargés.",[["Réessayer",() => { walkingFailed = false; }]]));
    } else if (walking) {
      const possible = shown.filter(item => H.walkMatch(item,state,metro).status === "possible").length;
      const text = plural(walkMissingCount,"annonce","annonces") + " sans estimation à pied pour ces critères" +
        (visibleZone ? " dans la zone visible" : "") +
        (possible ? " · " + number(possible) + " à confirmer (seule la rue est connue)" : "") + ".";
      const action = walkHiddenCount ? "Voir aussi " + (walkHiddenCount === 1 ? "celle à confirmer" : "les " + number(walkHiddenCount) + " à confirmer") :
        possible ? "Masquer " + (possible === 1 ? "celle à confirmer" : "les " + number(possible) + " à confirmer") : "";
      lines.push(precisionLine("metro",text,action,"include-approx",Boolean(walkHiddenCount)));
    } else if (state.radius) {
      const exact = shown.reduce((count,item) => count + Number(Boolean(item.exact)),0);
      const approx = shown.length - exact;
      lines.push(precisionLine("metro",number(exact) + (exact > 1 ? " positions précises" : " position précise") + " · " +
        number(approx) + (approx > 1 ? " positions approximatives" : " position approximative")));
    }
    const reviewed = Object.keys(conditions).find(key => conditions[key] === "only");
    for (const [key,reason] of Object.entries(conditionReasons)) {
      if (reviewed && reviewed !== key) continue;
      const choose = value => () => { conditions[key] = value; };
      const count = setAsideCount[key], one = count === 1, total = plural(count,"annonce","annonces");
      const back = ["Revenir aux autres annonces",choose("")];
      if (!count) {
        if (reviewed) lines.push(actionLine(key,"Aucune annonce écartée pour ce motif avec ces critères.",[back]));
      } else if (reviewed) lines.push(actionLine(key,total + " : " + reason + ".",[back,["Les mêler aux autres",choose("all")]]));
      else if (conditions[key] === "all") lines.push(actionLine(key,"Dont " + total + " : " + reason + ".",[[one ? "L’écarter" : "Les écarter",choose("")]]));
      else lines.push(actionLine(key,total + (one ? " écartée : " : " écartées : ") + reason + ".",[[one ? "La revoir" : "Les revoir",choose("only")]]));
    }
    $("result-precision").replaceChildren(...lines);
    $("result-precision").hidden = !lines.length;
  }
  function renderList(resetScroll = true) {
    const scoped = activeGroup ? filtered.filter(item => activeGroup.has(item.id)) : filtered;
    const state = settings();
    shown = H.sort(scoped,$("sort").value,state);
    $("selection-bar").hidden = !activeGroup;
    $("result-count").textContent = number(shown.length) + (shown.length === 1 ? " annonce" : " annonces");
    renderPrecision(state);
    $("cards").replaceChildren(...shown.slice(0,pageSize).map(card));
    $("more").hidden = shown.length <= pageSize;
    if (!shown.length) {
      let message = visibleZone ? "Aucune annonce dans cette zone avec ces critères." : "Aucune annonce pour ces critères.";
      if ($("new-only").checked && !newIds.size) message = "Aucune nouveauté dans le dernier relevé.";
      if (reviewName) message = "Aucune nouveauté depuis la dernière consultation.";
      const empty = el("div","empty",message);
      if (!visibleZone) {
        const reset = el("button",null,"Effacer les filtres");
        reset.type = "button"; reset.onclick = resetFilters;
        empty.append(reset);
      }
      $("cards").append(empty);
    }
    if (resetScroll) $("list-scroll").scrollTop = 0;
  }
  function updateStations() {
    const {lines,station,metroMode,radius} = metroChoix.read();
    const key = JSON.stringify([lines,station]);
    const enabled = $("show-stations").checked || Boolean(lines.length || station || radius || metroMode === "walk");
    document.querySelector(".metro-key").hidden = !enabled;
    if (!enabled) {
      stations.remove(); return;
    }
    if (activeStations !== key) {
      stations.clearLayers();
      for (const st of metro.stationsFor(lines,station)) {
        const name = st.name + " · " + st.lines.join(", ");
        const icon = L.divIcon({className:"metro-pin",html:'<span class="station-pin">M</span>',iconSize:[0,0],iconAnchor:[0,0]});
        L.marker([st.lat,st.lon],{icon,pane:"stations",keyboard:false,title:name})
          .bindTooltip(el("span",null,name),{direction:"top",offset:[0,-7]}).addTo(stations);
      }
      activeStations = key;
    }
    stations.addTo(map);
  }
  function drawPins() {
    pins.clearLayers(); pinElements.clear();
    const zoom = map.getZoom();
    const groups = H.groups(filtered,item => map.project([item.lat,item.lon],zoom),zoom < 14 ? 51 : 40);
    for (const group of groups) {
      const count = group.items.length, first = group.items[0];
      const isSelected = activeGroup ? group.items.every(x => activeGroup.has(x.id)) : chosen && group.items.some(x => x.id === chosen);
      const rent = H.rent(first), price = H.priceLabel(first);
      const families = H.familyCounts(group.items);
      const glyphs = families.map(({key}) => typeGlyph(key).outerHTML).join("");
      const name = count > 1 ? number(count) + " annonces · " + families.map(({label,count}) => number(count) + " × " + label.toLowerCase()).join(", ") : label(first) + " · " + price.amount + (rent.amount == null ? price.period : "");
      const inner = count > 1 ? '<span class="group-pin' + (count >= 100 ? ' large' : '') + '">' + number(count) + '<b class="group-types">' + glyphs + '</b></span>' :
        '<span class="price-pin' + (first.exact ? '' : ' approx') + (families[0].key === "entier" ? '' : ' room') + '">' + glyphs + (rent.amount != null ? price.amount : first.quotedPrice == null ? 'Location' : el("span",null,price.amount + price.period).innerHTML) + '</span>';
      // L’ancre a une surface de focus réelle, son contenu visuel est centré sur la coordonnée.
      const icon = L.divIcon({className:"list-pin" + (isSelected ? " selected-pin" : ""),html:inner,iconSize:[24,24],iconAnchor:[12,12]});
      const marker = L.marker([group.lat,group.lon],{icon,title:name,alt:name,riseOnHover:true}).addTo(pins);
      const element = marker.getElement();
      element?.setAttribute("aria-label",name);
      for (const item of group.items) pinElements.set(item.id,element);
      const activate = keyboard => {
        if (count === 1) { openItem(first,{fromPin:true,keyboard}); return; }
        map.closePopup(); chosen = null;
        activeGroup = new Set(group.items.map(x => x.id));
        if (H.pile(group.items,first)?.items.length === count) {
          pageSize = 35; renderList();
          openItem(shown[0],{fromPin:true,keyboard});
          return;
        }
        const bounds = L.latLngBounds(group.items.map(x => [x.lat,x.lon]));
        if (bounds.getNorthEast().distanceTo(bounds.getSouthWest()) > 80 && zoom < 16) {
          iso.fit(map,iso.extent(group.items.map(x => [x.lat,x.lon])),55,Math.min(16,zoom + 2));
        }
        pageSize = 35; renderList(); drawPins();
        showListOnPhone();
        if (keyboard) focusList();
      };
      marker.on("click",() => activate(false));
      // Leaflet ne traduit pas Entrée en clic sur une épingle sans bulle liée.
      element?.addEventListener("keydown",event => {
        if ((event.key !== "Enter" && event.key !== " ") || event.repeat) return;
        event.preventDefault(); event.stopPropagation();
        activate(true);
      });
    }
  }
  function refreshZone() {
    if (visibleZone) {
      const {bounds,zoom} = reviewZone || {bounds:map.getPixelBounds(),zoom:map.getZoom()};
      // Le filtrage suit le rectangle à l'écran dans les deux orientations.
      const inZone = item => H.mapped(item) && bounds.contains(map.project([item.lat,item.lon],zoom));
      filtered = matches.filter(inZone);
      walkMissingCount = withoutWalk.filter(inZone).length;
      walkHiddenCount = hiddenWalk.filter(inZone).length;
      unconfirmedCount = unconfirmed.filter(inZone).length;
      unknownAreaCount = unknownArea.filter(inZone).length;
      for (const key in setAside) setAsideCount[key] = setAside[key].filter(inZone).length;
    } else {
      filtered = matches;
      walkMissingCount = withoutWalk.length;
      walkHiddenCount = hiddenWalk.length;
      unconfirmedCount = unconfirmed.length;
      unknownAreaCount = unknownArea.length;
      for (const key in setAside) setAsideCount[key] = setAside[key].length;
    }
    $("zone-summary").hidden = !visibleZone;
    $("zone-summary").firstElementChild.textContent = reviewZone ? "Dans la zone enregistrée" : "Dans la zone visible";
    $("zone-visible").setAttribute("aria-pressed",String(visibleZone));
  }
  // Les trajets ne servent qu’au mode « À pied » : la liste précédente reste affichée pendant leur chargement.
  function waitForWalking() {
    if (metro.hasWalkingData() || walkingFailed) return false;
    $("result-count").textContent = "Chargement des temps à pied…";
    if (walkingPending) return true;
    walkingPending = true;
    loadWalking().then(metro.setWalkingData,() => { walkingFailed = true; }).then(() => {
      walkingPending = false;
      if (metroChoix.read().metroMode !== "walk") return;
      cancelAnimationFrame(activeFrame);
      render();
    });
    return true;
  }
  function render(resetScroll = true) {
    activeFrame = 0;
    cancelAnimationFrame(zoneFrame);
    const state = settings();
    const {metroMode,...criteria} = state;
    if (reviewName) state.consultation = H.consultation(personnel.consultations.get(reviewName),releves,collections);
    const ownRoom = H.ownRoomSearch(state.kind);
    $("area-label").textContent = ownRoom ? "Surface de ma chambre" : "Surface minimum";
    $("area").placeholder = ownRoom ? "Minimum" : "Indifférente";
    $("area").setAttribute("aria-label",ownRoom ? "Surface minimum de ma chambre en mètres carrés" : "Surface minimum en mètres carrés");
    $("private-area-option").hidden = ownRoom;
    $("consultation").hidden = !reviewName;
    $("consultation-name").textContent = reviewName || "";
    const walking = metroMode === "walk";
    const active = walking || Object.values(criteria).some(value => Array.isArray(value) ? value.length : Boolean(value)) || $("show-stations").checked;
    $("reset").hidden = !active && !visibleZone;
    $("metro-open").classList.toggle("active-control",Boolean(walking || state.lines.length || state.station || state.radius || state.includeApprox || $("show-stations").checked));
    // Sur téléphone, le bouton a sa propre ligne et peut nommer les lignes choisies.
    const lineLabel = state.lines.length === 1 ? "Ligne " + state.lines[0] :
      onPhone.matches && state.lines.length <= 4 ? "Lignes " + state.lines.join(", ") : state.lines.length + " lignes";
    const proximity = walking ? (state.walkMinutes ? number(Number(state.walkMinutes)) + " min" : "À pied") :
      (state.radius ? number(Number(state.radius)) + " m" : "");
    const metroLabel = [state.station || (state.lines.length ? lineLabel : "Métro"),proximity].filter(Boolean).join(" · ");
    $("metro-label").textContent = metroLabel;
    $("metro-open").title = metroLabel;
    for (const filter of document.querySelectorAll("#filters .filter")) {
      filter.classList.toggle("is-active",[...filter.querySelectorAll("input,select")]
        .some(control => control.type === "checkbox" ? control.checked && !control.closest("[hidden]") : control.value !== ""));
    }
    if (walking && waitForWalking()) return;
    withoutWalk = []; hiddenWalk = [];
    matches = H.filter(listings,state,metro,personnel.hidden,item => withoutWalk.push(item),item => hiddenWalk.push(item));
    // Ce que chaque critère écarte, tous les autres restant appliqués.
    unconfirmed = state.strictBudget && state.budget !== "" ?
      H.filter(listings,{...state,strictBudget:false},metro,personnel.hidden).filter(item => !H.rent(item).confirmed) : [];
    unknownArea = ownRoom && state.area !== "" ?
      H.filter(listings,{...state,area:""},metro,personnel.hidden).filter(item => item.privateArea == null) : [];
    for (const key in conditions) {
      setAside[key] = H.filter(listings,{...state,...H.defaultConditions,[key]:"only"},metro,personnel.hidden);
    }
    refreshZone();
    for (const {d,shape} of boundaries) {
      const selected = String(d.number) === state.district;
      shape.setStyle({color:selected ? "#a8412e" : "#647c68",weight:selected ? 2.4 : 1.2,fillOpacity:selected ? .12 : .045});
    }
    renderList(resetScroll); updateStations(); drawPins();
  }
  function filterChanged() {
    activeGroup = null; chosen = null; pageSize = 35; map.closePopup();
    cancelAnimationFrame(activeFrame);
    activeFrame = requestAnimationFrame(() => render());
  }
  // Masquer une annonce garde la sélection, la place dans la liste et un point de reprise au clavier.
  function hiddenChanged(id) {
    if (!id) { filterChanged(); return; }
    const index = Math.max(0,shown.findIndex(item => item.id === id));
    const focused = document.activeElement?.closest(".listing,.leaflet-popup");
    // Une fiche ouverte depuis la liste y ramène. Ouverte depuis une épingle, elle laisse sur la carte.
    if (popup?.isOpen() && popupOrigin && !popupOrigin.fromPin) showListOnPhone();
    popupOrigin = null; chosen = null; map.closePopup();
    activeGroup?.delete(id);
    if (!activeGroup?.size) activeGroup = null;
    cancelAnimationFrame(activeFrame);
    activeFrame = requestAnimationFrame(() => {
      render(false);
      if (!focused) return;
      if (onPhone.matches && !document.body.classList.contains("mobile-results")) $("mobile-toggle").focus();
      else focusList(index);
    });
  }
  function leaveReview() {
    if (!reviewName) return;
    reviewName = reviewZone = reviewCriteria = null;
    personnel.setReview(null);
  }
  function criteriaChanged() {
    leaveReview();
    filterChanged();
  }
  function resetFilters() {
    leaveReview();
    visibleZone = false;
    // Le bouton « reset » du formulaire masque sa méthode du même nom.
    HTMLFormElement.prototype.reset.call($("filters"));
    metroChoix.updateMode();
    addressSearch?.reset();
    fitParis();
    $("source").value = source = "";
    for (const key in conditions) conditions[key] = "";
    filterChanged();
  }
  function closeMetro() {
    $("metro-panel").hidden = true; $("metro-open").setAttribute("aria-expanded","false");
  }
  $("filters").addEventListener("submit",event => event.preventDefault());
  $("metro-open").onclick = () => {
    const open = $("metro-panel").hidden;
    $("metro-panel").hidden = !open;
    $("metro-open").setAttribute("aria-expanded",String(open));
  };
  $("metro-done").onclick = () => { closeMetro(); $("metro-open").focus(); };
  document.addEventListener("click",event => { if (!event.target.closest(".metro-filter")) closeMetro(); });
  document.addEventListener("keydown",event => {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    if (!$("metro-panel").hidden) { closeMetro(); $("metro-open").focus(); return; }
    // Les dialogues et les suggestions d’adresse gèrent déjà Échap.
    if (!popup?.isOpen() || document.querySelector("dialog[open]") || event.target.closest("#adresse-recherche")) return;
    const active = document.activeElement;
    const leaving = active === document.body || active.closest(".leaflet-popup,.listing,#map");
    map.closePopup();
    if (leaving) returnFocus();
  });
  for (const id of ["kind","rooms","district","strict-budget","private-area","new-only","max-age","advertiserType"]) $(id).addEventListener("change",criteriaChanged);
  $("show-stations").addEventListener("change",filterChanged);
  $("district").addEventListener("change",() => {
    const district = boundaries.find(({d}) => String(d.number) === $("district").value);
    if (district) iso.fit(map,district.extent,20,iso.detailZoom); else fitParis();
  });
  for (const id of ["budget","area"]) $(id).addEventListener("input",criteriaChanged);
  $("reset").onclick = resetFilters;
  $("consultation-mark").onclick = () => {
    if (reviewName) personnel.markConsulted(reviewName,reviewCriteria);
    onConsultationChange();
  };
  $("consultation-close").onclick = criteriaChanged;
  $("sort").onchange = () => { pageSize = 35; renderList(); };
  $("clear-selection").onclick = () => { activeGroup = null; chosen = null; renderList(); drawPins(); };
  $("more").onclick = () => {
    const start = pageSize;
    pageSize += 35;
    $("cards").append(...shown.slice(start,pageSize).map(card));
    $("more").hidden = shown.length <= pageSize;
  };
  $("mobile-toggle").onclick = () => {
    if (document.body.classList.contains("mobile-results")) showMapOnPhone();
    else showListOnPhone();
  };
  $("vers-annonces").onclick = () => { showListOnPhone(); focusList(); };
  $("zoom-in").onclick = () => map.zoomIn();
  $("zoom-out").onclick = () => map.zoomOut();
  function allParis() {
    if (visibleZone) leaveReview();
    visibleZone = false;
    addressSearch?.reset();
    fitParis();
    filterChanged();
  }
  $("zone-visible").onclick = () => {
    visibleZone = !visibleZone;
    criteriaChanged();
  };
  $("zone-all").onclick = () => {
    allParis();
    $(document.body.classList.contains("mobile-results") ? "sort" : "zone-visible").focus();
  };
  $("recenter").onclick = allParis;
  map.on("dragstart",() => { if (visibleZone) activeGroup = null; });
  map.on("moveend resize",() => {
    if (!visibleZone || activeFrame) return;
    cancelAnimationFrame(zoneFrame);
    zoneFrame = requestAnimationFrame(() => {
      if (!visibleZone) return;
      refreshZone(); pageSize = 35; renderList(); drawPins();
    });
  });
  map.on("zoomend", drawPins);
  map.on("zoomend",() => {
    if (map.getZoom() > 14.5) districtLabels.remove(); else districtLabels.addTo(map);
  });
  if (typeof ResizeObserver === "function") new ResizeObserver(() => map.invalidateSize({pan:false})).observe($("map"));

  const about = $("about-body");
  function suiviSource(key, name, data) {
    const section = el("section","collection-source");
    section.dataset.collectionSource = key;
    section.append(el("h3",null,name));
    const log = window.UchiRelevesUI.lines(data,window.UchiSuiviReleves?.[key]);
    section.append(el("p",null,log.success));
    if (log.warning) section.append(el("p","collection-error",log.warning));
    if (log.error) section.append(el("p","collection-error",log.error));
    about.append(section);
    return section;
  }
  const casaneaInfo = suiviSource("casanea",catalogue.demo ? "Exemples fictifs · appartements" : "Casanea",catalogue);
  if (snapshot && !catalogue.demo) {
    casaneaInfo.append(el("p",null,number(catalogue.listings.length) + " fiches uniques sur " + number(catalogue.reportedTotal) + " annoncées. " +
      catalogue.pagesFetched + " pages consultées sur " + catalogue.totalPages + "."));
    casaneaInfo.append(link("Voir le catalogue parisien sur Casanea",catalogue.listingUrl));
  }
  const colocsInfo = suiviSource("colocs",catalogue.demo ? "Exemples fictifs · chambres" : "La Carte des Colocs",colocs);
  if (colocs?.asOf) {
    const scope = colocs.coverage?.jours ? " · Recherche des annonces publiées ou remontées récemment" : "";
    colocsInfo.append(el("p",null,number(extraListings.length) +
      (extraListings.length === 1 ? " fiche" : " fiches") + scope + "."));
  }
  const picker = el("label","stack","Filtrer par source");
  const select = el("select"); select.id = "source";
  select.add(new Option("Toutes les sources",""));
  for (const name of sources) select.add(new Option(name + " (" + number(counts.get(name)) + ")",name));
  select.onchange = () => {source = select.value; criteriaChanged();};
  picker.append(select); about.append(picker);
  about.append(el("p",null,"La source indique le site de diffusion. Pour les fiches Casanea, la catégorie colocation est déduite du texte de l’annonce."));
  about.append(el("p",null,"Le budget compare le total charges comprises indiqué ou reconstitué à partir du loyer hors charges et des charges mensuelles. Si le total reste inconnu, le filtre utilise le montant publié. Un tarif à la nuit, à la semaine ou pour un séjour, comme un montant dont la périodicité est à vérifier, reste consultable mais sort du filtre de budget et du classement par prix. Avec un plafond, la case « Charges comprises confirmées » retient uniquement les totaux établis pour le logement entier ou la part individuelle proposée."));
  about.append(el("p",null,"Les annonces dont le texte dit qu’un abonnement est nécessaire pour candidater sont écartées par défaut. La liste indique leur nombre et permet de les revoir. Quand un service payant est cité sans être dit obligatoire, l’annonce reste visible avec sa phrase."));
  about.append(el("p",null,"Les annonces dont le texte réserve le bail à une résidence secondaire ou à une société sont aussi écartées par défaut, avec le même retour possible. Un bail mobilité, une mention isolée du Code civil ou un barème d’honoraires restent visibles et signalés."));
  about.append(el("p",null,"« Diffusée » reprend la date du diffuseur, « Remontée » une date plus récente que la première connue. « Vue par Uchi » signifie que l’annonce figurait dans le dernier relevé, pas que le logement est libre. Casanea indique aussi quand elle a revu l’annonce chez le diffuseur ; un écart de plus de trois jours est signalé. À partir de 30 jours, l’annonce est écartée par défaut : la liste indique leur nombre et permet de les revoir. L’âge de diffusion, lui, n’écarte rien sans ton choix."));
  about.append(el("p",null,"Pour une chambre en colocation ou chez l’habitant, le filtre de surface porte sur la chambre seule. Pour les autres recherches, il utilise la valeur publiée. La case « Surface privative » utilise la surface de la chambre quand elle est précisée, ou celle du logement pour une location entière."));
  about.append(el("p",null,"Le filtre « Pièces » utilise le nombre de pièces indiqué dans l’annonce. Pour une colocation, le catalogue ne précise pas toujours si ce chiffre décrit le logement entier ou la partie proposée. Les annonces sans nombre indiqué restent visibles avec « Toutes »."));
  const precise = listings.filter(item => item.exact && H.mapped(item)).length;
  const nMapped = listings.filter(H.mapped).length;
  about.append(el("h3",null,"Localisation"));
  about.append(el("p",null,number(nMapped) + " annonces ont un point sur la carte, dont " + number(precise) + " avec une position déclarée précise. Un cercle numéroté regroupe des annonces proches. Un prix au contour pointillé indique un point approximatif."));
  const geoCredits = el("p");
  geoCredits.append("Stations · ",link(geo.sources.stations.name,geo.sources.stations.url)," (",link(geo.sources.stations.license,geo.sources.stations.licenseUrl),"). Contours · ",link(geo.sources.districts.name,geo.sources.districts.url)," (",link("ODbL",geo.sources.districts.licenseUrl),").");
  about.append(geoCredits);
  about.append(el("h3",null,"Trajets à pied jusqu’au métro"));
  const walkCredits = el("p");
  walkCredits.append("Estimations à 4,5 km/h jusqu’à une entrée, calculées sur le réseau piéton local. Entrées du ",
    link("référentiel Île-de-France Mobilités (Licence Ouverte)","https://prim.iledefrance-mobilites.fr/fr/jeux-de-donnees/acces"),
    " · Réseau ",link("© contributeurs OpenStreetMap (ODbL)","https://www.openstreetmap.org/copyright"),".");
  about.append(walkCredits);
  about.append(el("h3",null,"Fond de carte"));
  const mapCredits = el("p");
  mapCredits.append("Le fond pixel couvre Paris, ses deux bois et leurs abords. Les rues et les empreintes des bâtiments proviennent d’OpenStreetMap. Les hauteurs manquantes sont estimées. ",
    link("Extrait Île-de-France","https://download.geofabrik.de/europe/france/ile-de-france.html")," · ",
    link("Rendu iso-cities","https://github.com/RayNCooper/iso-cities"),".");
  about.append(mapCredits);
  $("about-open").onclick = () => $("about").showModal();
  $("about-close").onclick = () => $("about").close();
  $("about").addEventListener("click",event => { if (event.target === $("about")) {
    const rect = $("about").getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) $("about").close();
  }});

  function readSearch() {
    const center = map.getCenter();
    return {...settings(), showStations:$("show-stations").checked, sort:$("sort").value, visibleZone,
      view:{lat:center.lat, lon:center.lng, zoom:map.getZoom()}};
  }
  function applySearch(state, name = null) {
    reviewName = name;
    reviewCriteria = name ? JSON.stringify(state) : null;
    personnel.setReview(name);
    addressSearch?.reset();
    const selects = {district:"",kind:"",rooms:"",source:"",sort:"recent",advertiserType:""};
    for (const [id,fallback] of Object.entries(selects)) {
      const select = $(id), value = String(state[id] ?? fallback);
      select.value = Array.from(select.options).some(option => option.value === value) ? value : fallback;
    }
    source = $("source").value;
    for (const key in conditions) conditions[key] = ["only","all"].includes(state[key]) ? state[key] : "";
    for (const id of ["budget","area"]) {
      const raw = state[id];
      $(id).value = raw !== "" && raw != null && Number.isFinite(Number(raw)) && Number(raw) >= 0 ? String(raw) : "";
    }
    for (const [id,key] of [["strict-budget","strictBudget"],["private-area","privateArea"],
      ["show-stations","showStations"],["new-only","newOnly"]]) $(id).checked = state[key] === true;
    if (name) $("new-only").checked = false;
    $("max-age").value = state.maxAge || "";
    metroChoix.restore(state);
    visibleZone = state.visibleZone === true;
    const {lat,lon,zoom} = state.view || {};
    if ([lat,lon,zoom].every(Number.isFinite) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) {
      map.setView([lat,lon],Math.max(map.getMinZoom(),Math.min(map.getMaxZoom(),zoom)),{animate:false});
    } else {
      const district = districts.find(({d}) => String(d.number) === $("district").value);
      if (district) iso.fit(map,district.extent,18,iso.detailZoom); else fitParis();
    }
    reviewZone = name && visibleZone ? {bounds:map.getPixelBounds(),zoom:map.getZoom()} : null;
    filterChanged();
  }
  function onConsultationChange(name) {
    if (!reviewName) return;
    if (name === reviewName || JSON.stringify(personnel.searches.get(reviewName)) !== reviewCriteria) leaveReview();
    filterChanged();
  }
  const personnel = window.UchiPersonnel.create({readSearch,applySearch,listings,metroNote,tracking,sourceVerification,typeBadge,advertButton,releves,
    // Les favoris et les annonces masquées se partagent depuis le site en ligne, pas depuis une copie ouverte en local.
    partage:!catalogue.demo && location.protocol !== "file:" && location.hostname !== "127.0.0.1",
    onHiddenChange:hiddenChanged,onConsultationChange});
  const initialReview = personnel.openReview, initialCriteria = personnel.searches.get(initialReview);
  if (initialCriteria) applySearch(initialCriteria,initialReview);
  else render();
})();
