"use strict";

window.UchiLogements = (() => {
  const euros = new Intl.NumberFormat("fr-FR", {maximumFractionDigits: 2});
  const shortDate = new Intl.DateTimeFormat("fr-FR", {day:"numeric", month:"short", year:"numeric"});
  const number = value => euros.format(value);
  const money = value => value == null ? "Prix non indiqué" : number(value) + " €";
  const mapped = item => Number.isFinite(item.lat) && Number.isFinite(item.lon);
  const types = {
    entier: "Logement entier",
    entier_colocation: "Logement entier, colocation acceptée",
    colocation: "Chambre en colocation",
    chez_habitant: "Chambre chez l’habitant",
    chambre: "Chambre",
    indetermine: "Type indéterminé",
  };
  const roomTypes = new Set(["chambre", "colocation", "chez_habitant"]);
  const wholeType = item => item.type === "entier" || item.type === "entier_colocation";
  const chargeLabels = {CC:"charges comprises", HC:"hors charges"};
  const advertiserTypes = new Map([
    ["particulier","Particulier"],
    ["professionnel","Professionnel"],
    ["non_renseigne","Non renseigné"],
  ]);
  const advertiserType = item => advertiserTypes.has(item.advertiserType) ? item.advertiserType : "non_renseigne";
  const advertiserLabel = item => advertiserTypes.get(advertiserType(item));

  // Le diffuseur est nommé par son lien : cette ligne ne dit que qui publie l’annonce.
  function advertiserLine(item) {
    const label = advertiserLabel(item);
    if (!item.advertiser || item.advertiser === item.source) return "Annonceur · " + label;
    return "Annonceur · " + item.advertiser + (advertiserType(item) === "non_renseigne" ? "" : " (" + label.toLowerCase() + ")");
  }

  const needsSubscription = item => item.application?.access === "required";
  const applicationLabel = item => !item.application ? "" : needsSubscription(item) ?
    "Abonnement obligatoire pour candidater" : "Candidature par un service payant, obligation à confirmer";

  // Familles distinguées d’un coup d’œil, de la plus autonome à la moins précise.
  const families = {
    entier:"Logement entier", coloc:"Chambre en coloc", habitant:"Chambre chez l’habitant",
    chambre:"Chambre", inconnu:"Type à confirmer",
  };
  const familyOf = item => ({entier:"entier",entier_colocation:"entier",colocation:"coloc",chez_habitant:"habitant",
    chambre:"chambre"})[item.type] || "inconnu";
  const familyLabel = item => item.type === "entier_colocation" ? "Logement entier, coloc acceptée" : families[familyOf(item)];
  function familyCounts(items) {
    const counts = new Map();
    for (const item of items) counts.set(familyOf(item),(counts.get(familyOf(item)) || 0) + 1);
    return Object.keys(families).filter(key => counts.has(key)).map(key => ({key,label:families[key],count:counts.get(key)}));
  }
  // L’annonce d’origine passe avant Casanea. Sans elle, la destination est annoncée.
  function advert(item) {
    if (item.sourceUrl) return {url:item.sourceUrl,place:"chez " + (item.origin || item.source || "le diffuseur")};
    return item.origin ? {url:item.url,place:"chez " + item.origin} : {url:item.url,place:"sur Casanea seulement",casaneaOnly:true};
  }
  // Relevé du 11 décembre 2026 : plus de neuf annonces sur dix de Foncia et ParuVendu sont plus récentes.
  const OLD_AFTER_DAYS = 90;
  const parisDay = new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Paris"});
  const longDay = new Intl.DateTimeFormat("fr-FR",{dateStyle:"long",timeZone:"UTC"});
  const dayOf = value => Number.isFinite(value) ? parisDay.format(value) : "";
  const validDay = value => typeof value === "string" && Number.isFinite(Date.parse(value.slice(0,10))) ? value.slice(0,10) : "";
  const daysBetween = (from, to) => Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);
  const dayLabel = day => longDay.format(new Date(day));
  function ago(day, today) {
    const days = daysBetween(day,today);
    if (days <= 0) return "aujourd’hui";
    if (days === 1) return "hier";
    const [a,b] = [day,today].map(value => value.split("-").map(Number));
    const months = (b[0] - a[0]) * 12 + b[1] - a[1] - (b[2] < a[2] ? 1 : 0);
    if (months < 2) return "il y a " + days + " jours";
    return "il y a " + (months < 24 ? months + " mois" : Math.floor(months / 12) + " ans");
  }
  // La date courante du diffuseur peut être une remontée : la plus ancienne date connue reste à part.
  function diffusion(item) {
    const latest = validDay(item.published);
    const first = [latest,validDay(item.firstPublished),validDay(item.createdAt)].filter(Boolean).sort()[0] || "";
    return {latest:latest || first,first,bumped:Boolean(latest && daysBetween(first,latest) > 1)};
  }
  const ageInDays = (item, now = Date.now()) => {
    const {latest} = diffusion(item);
    return latest ? daysBetween(latest,dayOf(now)) : null;
  };
  // Chaque date garde son sens : diffuseur, suivi d’Uchi, dernière vue chez le diffuseur, confirmation.
  function ageNotes(item, now = Date.now()) {
    const today = dayOf(now), {latest,first,bumped} = diffusion(item);
    const followed = dayOf(item.firstObservedAt), seen = dayOf(item.lastObservedAt), sourceSeen = validDay(item.sourceSeen);
    const parts = [];
    if (bumped) parts.push("Remontée " + ago(latest,today),"première diffusion " + ago(first,today));
    else if (latest) parts.push("Diffusée " + ago(latest,today));
    else if (followed) parts.push("Suivie par Uchi depuis le " + dayLabel(followed));
    if (seen) parts.push("vue par Uchi " + ago(seen,today));
    const notes = [];
    if (parts.length) notes.push({text:parts.join(" · "),strong:latest !== "" && daysBetween(latest,today) >= OLD_AFTER_DAYS,
      title:[bumped && "Remontée le " + dayLabel(latest),first && "Première diffusion connue le " + dayLabel(first),
        followed && "Suivie par Uchi depuis le " + dayLabel(followed),seen && "Dernière observation le " + dayLabel(seen)]
        .filter(Boolean).join(". ")});
    if (seen && sourceSeen && daysBetween(sourceSeen,seen) > 3) {
      notes.push({text:"Pas revue par Casanea chez " + (item.source || "le diffuseur") + " depuis le " + dayLabel(sourceSeen),strong:true,title:""});
    }
    if (validDay(item.confirmed)) {
      notes.push({text:"Confirmée sur " + (item.origin || item.source) + " " + ago(item.confirmed,today),strong:false,title:""});
    }
    return notes;
  }
  const leaseLabels = {
    secondary:"Résidence secondaire uniquement", company:"Société seule signataire",
    secondary_or_company:"Résidence secondaire ou société uniquement", mobility:"Bail mobilité",
    mobility_or_not_main:"Bail mobilité, résidence secondaire ou société", main:"Résidence principale acceptée",
    main_or_other:"Résidence principale également acceptée", unsure:"Conditions de bail à confirmer",
  };
  const leaseLabel = item => leaseLabels[item.lease?.kind] || "";
  const excludesMainHome = item => ["secondary","company","secondary_or_company"].includes(item.lease?.kind);
  function conditionNotes(item) {
    return [[applicationLabel(item),item.application],[leaseLabel(item),item.lease]]
      .filter(([label]) => label).map(([label,{quote}]) => ({label,quote}));
  }
  // Mesuré au jour du relevé, et non à aujourd’hui : un catalogue ancien n’est pas écarté en bloc.
  const UNSEEN_AFTER_DAYS = 30;
  const noLongerSeen = item => {
    const seen = dayOf(item.lastObservedAt), sourceSeen = validDay(item.sourceSeen);
    return Boolean(seen && sourceSeen && daysBetween(sourceSeen,seen) >= UNSEEN_AFTER_DAYS);
  };
  // Motifs écartés par défaut. « only » les montre seuls, « all » les mêle aux autres annonces.
  const defaultConditions = Object.freeze({paidAccess:"",leaseAccess:"",staleAccess:""});
  // Revoir un motif montre toutes ses annonces, même celles qu’un autre motif écarte aussi.
  function conditionsAllow(item, settings) {
    const reasons = [[needsSubscription(item),settings.paidAccess],[excludesMainHome(item),settings.leaseAccess],
      [noLongerSeen(item),settings.staleAccess]];
    if (reasons.some(([,choice]) => choice === "only")) return reasons.some(([met,choice]) => met && choice === "only");
    return reasons.every(([met,choice]) => !met || choice === "all");
  }

  function rent(item) {
    const total = item.rentIncludingCharges;
    const fallback = item.price ?? item.rentExcludingCharges;
    return {
      amount: total ?? fallback,
      status: total != null ? "CC" : item.price != null ? item.chargeStatus : fallback != null ? "HC" : null,
      scope: item.priceScope,
      confirmed: total != null && (
        (item.priceScope === "room" && roomTypes.has(item.type)) ||
        (item.priceScope === "whole" && wholeType(item))
      ),
    };
  }

  // Un montant écarté du budget mensuel garde partout la même mention : sa périodicité, ou « à vérifier ».
  function priceLabel(item) {
    const {amount} = rent(item);
    if (amount != null) return {amount:money(amount),period:" / mois"};
    if (item.quotedPrice == null) return {amount:money(null),period:""};
    return {amount:money(item.quotedPrice),period:item.pricePeriod ? " " + item.pricePeriod : " · à vérifier"};
  }

  function rentLabel(value) {
    const scope = value.scope === "room" ? "part individuelle" :
      value.scope === "whole" ? "pour le logement" : "périmètre non précisé";
    return (chargeLabels[value.status] || "charges à vérifier") + " · " + scope;
  }

  function budgetSplit(items) {
    const confirmed = items.filter(item => rent(item).confirmed).length;
    return {confirmed,toCheck:items.length - confirmed};
  }

  function rentBreakdown(item) {
    const notes = [];
    if (item.rentExcludingCharges != null && rent(item).status !== "HC") notes.push(money(item.rentExcludingCharges) + " hors charges");
    if (item.monthlyCharges != null) notes.push(money(item.monthlyCharges) + " de charges/mois");
    return notes.join(" · ");
  }

  function rentDropLabel(item, drop) {
    if (!drop || item.priceScope !== drop.scope) return "";
    const field = drop.status === "CC" ? "rentIncludingCharges" : "rentExcludingCharges";
    const current = item[field] ?? (item.chargeStatus === drop.status ? item.price : null);
    if (current !== drop.amount) return "";
    const date = shortDate.format(new Date(drop.previousAsOf + "T12:00:00"));
    return "Baisse de " + money(drop.previousAmount) + " à " + money(drop.amount) + " / mois " +
      chargeLabels[drop.status] + " (loyer précédent relevé le " + date + ")";
  }

  // En colocation ou chez l’habitant, la surface du logement entier ne renseigne pas sur la chambre proposée.
  const ownRoomSearch = kind => kind === "colocation" || kind === "chez_habitant";
  const privateAreaOnly = settings => Boolean(settings.privateArea) || ownRoomSearch(settings.kind);

  function areaFor(item, privateOnly) {
    if (!privateOnly) return item.area ?? item.privateArea ?? item.totalArea;
    return wholeType(item) ? item.totalArea : item.privateArea;
  }
  const roomCount = item => Number.isInteger(item.rooms) && item.rooms > 0 ? item.rooms : null;

  function roomLabel(item) {
    const count = roomCount(item);
    if (count === null) return "Nombre de pièces non renseigné";
    const label = count + (count === 1 ? " pièce" : " pièces");
    return wholeType(item) ? label : label + " selon l’annonce";
  }

  function districtOf(item) {
    if (item.postalCode === "75116") return 16;
    if (!/^750(?:0[1-9]|1\d|20)$/.test(item.postalCode)) return null;
    return Number(item.postalCode.slice(-2));
  }
  const ordinal = value => value === 1 ? "1er" : value + "e";
  const location = item => districtOf(item) ? "Paris " + ordinal(districtOf(item)) : "Paris";

  // La distance de Haversine relie les deux points publiés, sans hypothèse de trajet.
  function distance(a, b) {
    const radians = Math.PI / 180;
    const dlat = (b.lat - a.lat) * radians;
    const dlon = (b.lon - a.lon) * radians;
    const h = Math.sin(dlat / 2) ** 2 + Math.cos(a.lat * radians) *
      Math.cos(b.lat * radians) * Math.sin(dlon / 2) ** 2;
    return 12742000 * Math.asin(Math.sqrt(Math.min(1, h)));
  }

  function metroIndex(stations, walkingData) {
    const lines = new Map([["", stations]]);
    const byName = new Map();
    for (const station of stations) {
      byName.set(station.name,station);
      for (const line of station.lines) {
        if (!lines.has(line)) lines.set(line, []);
        lines.get(line).push(station);
      }
    }
    const cache = new Map();
    function nearestOnLine(item, line) {
      const key = [item.lat, item.lon, line].join("|");
      if (cache.has(key)) return cache.get(key);
      let best = null;
      for (const station of lines.get(line) || []) {
        const metres = distance(station, item);
        if (!best || metres < best.metres) best = {station, metres};
      }
      cache.set(key, best);
      return best;
    }
    function selectedLines(selection) {
      return Array.isArray(selection) ? selection : selection ? [selection] : [];
    }
    function stationsFor(selection, stationName = "") {
      if (stationName) return byName.has(stationName) ? [byName.get(stationName)] : [];
      const selected = selectedLines(selection);
      if (!selected.length) return stations;
      return stations.filter(station => station.lines.some(line => selected.includes(line)));
    }
    function nearest(item, selection, stationName = "") {
      if (!mapped(item)) return null;
      if (stationName) {
        const station = byName.get(stationName);
        return station ? {station, metres:distance(item,station)} : null;
      }
      const selected = selectedLines(selection);
      if (!selected.length) return nearestOnLine(item,"");
      let best = null;
      for (const line of selected) {
        const match = nearestOnLine(item,line);
        if (match && (!best || match.metres < best.metres)) best = match;
      }
      return best;
    }
    function walkFrom(position, selection, stationName) {
      const route = walkingData.routes[position];
      if (!route) return null;
      const selected = selectedLines(selection);
      for (let i=0; i<route.length; i+=2) {
        const [name, served, entrance, entranceId] = walkingData.entrances[route[i+1]];
        if (stationName ? name !== stationName : selected.length && !selected.some(line => served.includes(line))) continue;
        const station = byName.get(name);
        if (!station) continue;
        const metres = route[i];
        return {station,lines:served,entrance,entranceId,metres,minutes:metres / (walkingData.speedKmh * 1000 / 60)};
      }
      return null;
    }
    function walk(item, selection, stationName = "") {
      if (item.exact !== true || !mapped(item) || !walkingData) return null;
      return walkFrom([item.lat,item.lon].map(value => Math.floor(value * 1e7 + 0.5)).join(","),selection,stationName);
    }
    // Rue connue sans numéro : temps depuis chaque point échantillonné le long de la voie.
    function walkRange(item, selection, stationName = "") {
      if (item.exact === true || !walkingData?.streets) return null;
      const street = item.street ?? walkingData.listingStreets?.[item.id];
      const positions = street ? walkingData.streets[street] : null;
      if (!positions?.length) return null;
      let best = null, maxMinutes = -Infinity;
      for (const position of positions) {
        const estimate = walkFrom(position,selection,stationName);
        if (!estimate) {
          maxMinutes = Infinity;
          continue;
        }
        if (!best || estimate.minutes < best.minutes) best = estimate;
        maxMinutes = Math.max(maxMinutes,estimate.minutes);
      }
      if (!best) return null;
      const {station,lines:served,entrance,entranceId} = best;
      return {minMinutes:best.minutes,maxMinutes,station,lines:served,entrance,entranceId,points:positions.length};
    }
    // Les trajets, lourds, peuvent arriver après l’ouverture de la carte.
    const hasWalkingData = () => Boolean(walkingData);
    const setWalkingData = data => { walkingData = data; };
    return {lines, byName, nearest, stationsFor, walk, walkRange, hasWalkingData, setWalkingData};
  }

  function walkMatch(item, settings, metro) {
    const selection = settings.lines ?? settings.line;
    const limit = settings.walkMinutes == null || settings.walkMinutes === "" ? null : Number(settings.walkMinutes);
    const estimate = metro.walk(item,selection,settings.station);
    if (estimate) return {status:limit === null || estimate.minutes <= limit ? "sure" : "out",estimate,range:null};
    const range = metro.walkRange?.(item,selection,settings.station) ?? null;
    if (!range) return {status:"missing",estimate:null,range:null};
    const status = limit === null || range.maxMinutes <= limit ? "sure" : range.minMinutes <= limit ? "possible" : "out";
    return {status,estimate:null,range};
  }

  // Une rue citée dans le texte de l’annonce est moins sûre qu’une rue donnée par le site : on le dit.
  function streetNote(item) {
    return item.streetSource === "description" ? "rue citée dans l’annonce" : "rue connue, numéro inconnu";
  }

  function locationLabel(item) {
    if (!mapped(item)) return "Position non communiquée";
    if (item.locationPrecision === "address") return "Adresse géocodée au numéro (BAN)";
    if (item.locationPrecision === "street") {
      if (item.streetSource !== "description") return "Repère de rue (position approximative)";
      const name = String(item.street ?? "").split("|")[1] ?? "";
      return "Rue citée dans l’annonce : " + name.charAt(0).toLowerCase() + name.slice(1) + " (position approximative)";
    }
    return item.exact ? "Position précise selon la source" : "Position approximative selon la source";
  }

  function walkRangeLabel(range) {
    // Bornes arrondies vers l’extérieur : la fourchette affichée contient toujours les temps calculés.
    if (range.minMinutes === range.maxMinutes) return number(Math.round(range.minMinutes * 10) / 10) + " min à pied";
    const low = Math.floor(range.minMinutes);
    if (!Number.isFinite(range.maxMinutes)) return number(low) + " min ou plus à pied";
    const high = Math.ceil(range.maxMinutes);
    return high === low ? number(low) + " min à pied" : number(low) + " à " + number(high) + " min à pied";
  }

  function filter(listings, settings, metro, hidden, onMissingWalk, onHiddenWalk) {
    return listings.filter(item => {
      if (hidden?.has(item.id)) return false;
      // Écartées par défaut, « only » les montre seules et « all » les mêle aux autres.
      if (!conditionsAllow(item,settings)) return false;
      if (settings.newOnly && !item.newInLatest) return false;
      // Sans date du diffuseur, l’âge est inconnu : l’annonce n’est pas écartée.
      if (settings.maxAge && ageInDays(item,settings.now) > Number(settings.maxAge)) return false;
      if (settings.consultation) {
        const {previous,loaded,baseline} = settings.consultation;
        if (!(item.firstObservedAt > (previous[item.collection] ?? baseline?.[item.collection]) && item.firstObservedAt <= loaded[item.collection])) return false;
        if (item.firstObservedAt <= baseline?.[item.collection]) return false;
      }
      if (settings.district && districtOf(item) !== Number(settings.district)) return false;
      if (settings.kind === "entier" ? !wholeType(item) : settings.kind && item.type !== settings.kind) return false;
      if (settings.source && item.source !== settings.source) return false;
      if (settings.advertiserType && advertiserType(item) !== settings.advertiserType) return false;
      if (settings.rooms) {
        const count = roomCount(item);
        if (count === null || (settings.rooms === "5+" ? count < 5 : count !== Number(settings.rooms))) return false;
      }
      if (settings.budget !== "" && settings.budget != null) {
        const {amount, confirmed} = rent(item);
        if (amount == null || amount > Number(settings.budget) || (settings.strictBudget && !confirmed)) return false;
      }
      if (settings.area !== "" && settings.area != null) {
        const area = areaFor(item, privateAreaOnly(settings));
        if (area == null || area < Number(settings.area)) return false;
      }
      if (settings.metroMode === "walk") {
        const {status} = walkMatch(item,settings,metro);
        if (status === "missing") onMissingWalk?.(item);
        if (status === "possible" && !settings.includeApprox) onHiddenWalk?.(item);
        return status === "sure" || (status === "possible" && Boolean(settings.includeApprox));
      }
      if (!settings.radius) return true;
      if (!settings.includeApprox && !item.exact) return false;
      const nearest = metro.nearest(item, settings.lines ?? settings.line, settings.station);
      return nearest !== null && nearest.metres <= Number(settings.radius);
    });
  }

  function sort(listings, order, settings = {}) {
    return [...listings].sort((a,b) => {
      if (order === "price") {
        const difference = (rent(a).amount ?? Infinity) - (rent(b).amount ?? Infinity);
        if (difference) return difference;
      }
      if (order === "area") {
        const difference = (areaFor(b, privateAreaOnly(settings)) ?? -Infinity) - (areaFor(a, privateAreaOnly(settings)) ?? -Infinity);
        if (difference) return difference;
      }
      return (b.published || "").localeCompare(a.published || "") || a.id.localeCompare(b.id);
    });
  }

  // Réunit les relevés de la même façon pour la carte et pour chercher.cjs.
  function assemble(collections) {
    const available = Object.values(collections).filter(data => data?.asOf);
    const loaded = Object.fromEntries(Object.entries(collections).map(([key,data]) =>
      [key,Date.parse(data?.observedAt || data?.asOf)]).filter(([,date]) => Number.isFinite(date)));
    const newIds = new Set(available.flatMap(data => data.tracking?.newIds || []));
    const tracking = {};
    for (const field of ["firstSeen","lastSeen","unavailable","firstPublished"]) {
      tracking[field] = Object.assign({}, ...available.map(data => data.tracking?.[field]));
    }
    const listings = Object.entries(collections).flatMap(([collection,data]) =>
      (Array.isArray(data?.listings) ? data.listings : []).map(item => ({
        ...item,collection,newInLatest:newIds.has(item.id) || item.newInLatest,
        firstObservedAt:Date.parse(tracking.firstSeen[item.id] || item.firstSeenAt),
        lastObservedAt:Date.parse(tracking.lastSeen[item.id] || item.lastSeenAt),
        firstPublished:tracking.firstPublished[item.id],
      })));
    return {listings,tracking,newIds,loaded};
  }
  // Nouveautés depuis la dernière consultation : repères par source et premier relevé de référence.
  const consultation = (previous, loaded, collections) => ({previous:previous || {}, loaded,
    baseline:{colocs:Date.parse(collections.colocs?.firstFullWatchAt)}});
  function groups(items, project, size) {
    const cells = new Map();
    for (const item of items) {
      if (!mapped(item)) continue;
      const point = project(item);
      const key = Math.floor(point.x / size) + "," + Math.floor(point.y / size);
      if (!cells.has(key)) cells.set(key, {items:[], lat:0, lon:0});
      const cell = cells.get(key);
      cell.items.push(item);
      cell.lat += item.lat;
      cell.lon += item.lon;
    }
    return [...cells.values()].map(cell => ({items:cell.items, lat:cell.lat / cell.items.length, lon:cell.lon / cell.items.length}));
  }

  // Annonces placées exactement au même point, dans l’ordre reçu. Au zoom maximal, elles restent superposées.
  function pile(items, item) {
    if (!mapped(item)) return null;
    const same = items.filter(other => other.lat === item.lat && other.lon === item.lon);
    const index = same.findIndex(other => other.id === item.id);
    if (same.length < 2 || index < 0) return null;
    const note = same.every(other => other.exact) ? "Ces annonces donnent la même position précise." :
      "Point approximatif : ces logements peuvent être à des adresses différentes.";
    return {items:same,index,note,previous:same.at(index - 1),next:same[(index + 1) % same.length]};
  }

  return {number, money, mapped, types, familyOf, familyLabel, familyCounts, assemble, consultation, advert, ago, diffusion, ageInDays, ageNotes, wholeType, advertiserLabel, advertiserLine, needsSubscription, excludesMainHome, defaultConditions, applicationLabel, leaseLabel, conditionNotes, rent, priceLabel, rentLabel, budgetSplit, ownRoomSearch, rentBreakdown, rentDropLabel, roomLabel, districtOf, ordinal, location, distance, metroIndex, walkMatch, walkRangeLabel, streetNote, locationLabel, filter, sort, groups, pile};
})();
