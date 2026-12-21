"use strict";

window.UchiSelectionLocale = (() => {
  const prefix = "uchi.selection.v1.";
  const models = new Map([["Appartement",{kind:"entier"}], ["Coloc",{kind:"colocation"}]]);
  const numericFields = ["price","quotedPrice","rentIncludingCharges","rentExcludingCharges","monthlyCharges","area","privateArea","totalArea","rooms","lat","lon"];
  const textFields = ["title","priceNote","pricePeriod","source","type","priceScope","chargeStatus","postalCode","advertiserType"];
  const record = value => value !== null && typeof value === "object" && !Array.isArray(value);
  const collections = ["casanea","colocs"];
  function cleanConsultation(value) {
    if (!record(value)) return {};
    return Object.fromEntries(collections.filter(key => Number.isFinite(value[key])).map(key => [key,value[key]]));
  }
  function nameOf(value) {
    if (typeof value !== "string" || !value.trim() || value.trim().length > 80) throw Error("Nom de recherche invalide.");
    return value.trim();
  }
  function cleanSearch(raw) {
    if (!record(raw)) throw Error("Critères de recherche invalides.");
    const result = {};
    for (const key of ["district","kind","rooms","budget","area","radius","walkMinutes","station","source","sort","advertiserType"]) {
      if (raw[key] === undefined || raw[key] === null) continue;
      if (typeof raw[key] !== "string" && !Number.isFinite(raw[key])) throw Error("Critère de recherche invalide.");
      result[key] = String(raw[key]);
    }
    if (raw.metroMode !== undefined) {
      if (raw.metroMode !== "radius" && raw.metroMode !== "walk") throw Error("Mode de proximité invalide.");
      result.metroMode = raw.metroMode;
    }
    for (const key of ["strictBudget","privateArea","includeApprox","showStations","visibleZone","newOnly"]) {
      if (raw[key] === undefined) continue;
      if (typeof raw[key] !== "boolean") throw Error("Option de recherche invalide.");
      result[key] = raw[key];
    }
    if (raw.maxAge !== undefined) {
      if (!["","30","90","180"].includes(raw.maxAge)) throw Error("Ancienneté maximale invalide.");
      result.maxAge = raw.maxAge;
    }
    for (const key of ["paidAccess","leaseAccess","staleAccess"]) {
      if (raw[key] === undefined) continue;
      if (!["","only","all"].includes(raw[key])) throw Error("Choix sur les annonces écartées invalide.");
      result[key] = raw[key];
    }
    if (raw.lines !== undefined) {
      if (!Array.isArray(raw.lines) || !raw.lines.every(line => typeof line === "string")) throw Error("Lignes de métro invalides.");
      result.lines = [...new Set(raw.lines)];
    }
    if (raw.view != null) {
      const {lat,lon,zoom} = raw.view;
      if (![lat,lon,zoom].every(Number.isFinite) || Math.abs(lat)>90 || Math.abs(lon)>180 || zoom<0 || zoom>24) throw Error("Vue de carte invalide.");
      result.view = {lat,lon,zoom};
    }
    return result;
  }

  function webLink(value) {
    if (typeof value !== "string") return "";
    try {
      const url = new URL(value);
      return ["http:","https:"].includes(url.protocol) ? url.href : "";
    } catch { return ""; }
  }
  function snapshot(item) {
    if (!record(item) || typeof item.id !== "string" || !item.id.trim()) throw Error("Identifiant d’annonce invalide.");
    const copy = {id:item.id};
    for (const key of numericFields) if (Number.isFinite(item[key])) copy[key] = item[key];
    for (const key of textFields) if (typeof item[key] === "string") copy[key] = item[key];
    for (const key of ["sourceUrl","url"]) {
      const url = webLink(item[key]);
      if (url) copy[key] = url;
    }
    if (item.exact === true) copy.exact = true;
    return copy;
  }
  function favoriteSnapshot(item) {
    const copy = snapshot(item);
    if (item.note === undefined) return copy;
    if (typeof item.note !== "string") throw Error("Note personnelle invalide.");
    copy.note = item.note.trim() ? item.note : "";
    return copy;
  }
  function decode(text) {
    const raw = JSON.parse(text);
    if (!record(raw) || raw.format !== "uchi-selection" || raw.version !== 1 ||
        !Array.isArray(raw.searches) || !Array.isArray(raw.favorites) ||
        (raw.hidden !== undefined && !Array.isArray(raw.hidden))) throw Error("Choisis un fichier de sélection exporté depuis Uchi.");
    return {
      searches:raw.searches.map(s => ({name:nameOf(s.name), criteria:cleanSearch(s.criteria)})),
      favorites:raw.favorites.map(favoriteSnapshot),
      hidden:(raw.hidden ?? []).map(snapshot)
    };
  }
  // Avec « partage », chaque favori ou masquage ajouté ou retiré attend d’être envoyé aux autres appareils.
  function open(getStorage,{partage = false} = {}) {
    let storage, dernierJeton = 0;
    const empty = () => ({r:new Map(models), f:new Map(), h:new Map(), c:new Map(), v:new Map(),
      p:new Map(), m:new Map(), n:new Map(), s:new Map()});
    const entries = empty();
    const {r:searches,f:favorites,h:hidden,c:consultations,v:review,n:notes,s:partages} = entries;
    // « p » et « m » gardent les changements à envoyer, pour les favoris et pour les annonces masquées.
    const listes = {favoris:{kind:"f",attente:"p"}, masquees:{kind:"h",attente:"m"}};
    const changement = action => ({action,jeton:Date.now()+"-"+(++dernierJeton)+"-"+Math.random()});
    function read() {
      if (!storage) return;
      const saved = empty();
      try {
        for (let i=0; i<storage.length; i++) {
          const key = storage.key(i);
          if (!key || !key.startsWith(prefix)) continue;
          const name = key.slice(prefix.length+2), kind = key[prefix.length];
          try {
            const data = JSON.parse(storage.getItem(key));
            if (kind === "r") {
              if (data === null) saved.r.delete(name);
              else saved.r.set(nameOf(name),cleanSearch(data));
            } else if ((kind === "f" || kind === "h") && data?.id === name) {
              saved[kind].set(name,kind === "f" ? favoriteSnapshot(data) : snapshot(data));
            } else if (kind === "c") {
              saved.c.set(nameOf(name),cleanConsultation(data));
            } else if (kind === "v" && name === "open") {
              saved.v.set(name,nameOf(data));
            } else if ((kind === "p" || kind === "m") && (data?.action === "ajouter" || data?.action === "retirer")) {
              saved[kind].set(name,{action:data.action,jeton:String(data.jeton)});
            } else if (kind === "n" && typeof data === "string") {
              saved.n.set(name,data);
            } else if (kind === "s" && data === true) {
              saved.s.set(name,true);
            }
          } catch { /* Une entrée illisible laisse les autres sélections accessibles. */ }
        }
        for (const kind of Object.keys(entries)) {
          entries[kind].clear();
          for (const [key,value] of saved[kind]) entries[kind].set(key,value);
        }
      } catch { storage = null; }
    }
    try { storage = getStorage(); read(); } catch { storage = null; }
    function write(kind,key,value) {
      if (value === null) entries[kind].delete(key); else entries[kind].set(key,value);
      if (!storage) return;
      const storageKey = prefix + kind + "." + key;
      try {
        if (value === null && !(kind === "r" && models.has(key))) storage.removeItem(storageKey);
        else storage.setItem(storageKey,JSON.stringify(value));
      } catch { storage = null; }
    }
    const save = (name,criteria) => write("r", nameOf(name), cleanSearch(criteria));
    const keepNote = item => {
      const existing = favorites.get(item.id);
      const note = existing?.note ?? notes.get(item.id);
      return item.note === undefined && note !== undefined ? {...item,note} : item;
    };
    const ranger = item => {
      write("f",item.id,keepNote(item));
      if (notes.has(item.id)) write("n",item.id,null);
    };
    const favorite = item => {
      const clean=favoriteSnapshot(item), nouveau=!favorites.has(clean.id);
      ranger(clean);
      if (partage && nouveau) write("p",clean.id,changement("ajouter"));
    };
    // Au premier partage, une ancienne annonce rejoint les autres sauf si elle a déjà été retirée ailleurs.
    function aEnvoyer(liste) {
      const presentes = entries[listes[liste].kind], attente = entries[listes[liste].attente];
      const envoi = [...attente].map(([id,{action,jeton}]) => ({id,action,jeton}));
      if (!partages.has(liste)) {
        for (const id of presentes.keys()) if (!attente.has(id)) envoi.push({id,action:"reprendre"});
      }
      return envoi.filter(({id,action}) => action === "retirer" || presentes.has(id)).map(change => {
        if (change.action === "retirer") return change;
        const {note,...annonce} = presentes.get(change.id);
        return {...change,annonce};
      });
    }
    // La liste reçue fait foi, sauf pour ce qui a changé ici depuis l’envoi.
    function recevoir(liste,annonces,envoi) {
      const {kind,attente:kindAttente} = listes[liste], presentes = entries[kind], attente = entries[kindAttente];
      const recus = new Map(annonces.map(snapshot).map(item => [item.id,item]));
      read();
      for (const {id,jeton} of envoi) if (jeton && attente.get(id)?.jeton === jeton) write(kindAttente,id,null);
      let modifie = false;
      for (const [id,{note}] of [...presentes]) {
        if (recus.has(id) || attente.has(id)) continue;
        if (note) write("n",id,note);
        write(kind,id,null); modifie = true;
      }
      for (const [id,item] of recus) {
        if (presentes.has(id) || attente.has(id)) continue;
        if (kind === "f") ranger(item); else write(kind,id,item);
        modifie = true;
      }
      if (!partages.has(liste)) write("s",liste,true);
      return modifie;
    }
    const hide = item => {
      const clean=snapshot(item), nouveau=!hidden.has(clean.id);
      write("h",clean.id,clean);
      if (partage && nouveau) write("m",clean.id,changement("ajouter"));
    };
    function seedConsultations(releves) {
      for (const name of searches.keys()) {
        const previous = consultations.get(name) || {};
        const next = {...cleanConsultation(releves),...previous};
        if (Object.keys(next).length > Object.keys(previous).length) write("c",name,next);
      }
    }
    return {
      searches, favorites, hidden, consultations, save, favorite, hide, read, seedConsultations, aEnvoyer, recevoir,
      get openReview() { return review.get("open"); },
      setReview(name) { write("v","open",searches.has(name) ? name : null); },
      markConsulted(name,releves,criteria) {
        read();
        if (!searches.has(name) || (criteria && JSON.stringify(searches.get(name)) !== criteria)) return;
        const previous = consultations.get(name) || {};
        const next = {...previous};
        for (const [key,value] of Object.entries(cleanConsultation(releves))) {
          next[key] = Math.max(value,previous[key] ?? -Infinity);
        }
        write("c",name,next);
      },
      get persistent() { return Boolean(storage); },
      dropSearch(name) {
        write("r",name,null);
        if (consultations.has(name)) write("c",name,null);
        if (review.get("open") === name) write("v","open",null);
      },
      unfavorite(id) {
        write("f",id,null);
        if (partage) write("p",id,changement("retirer"));
      },
      unhide(id) {
        write("h",id,null);
        if (partage) write("m",id,changement("retirer"));
      },
      setNote(id,note) {
        const item = favorites.get(id);
        if (item) favorite({...item,note});
      },
      isStorageKey:key => key === null || key.startsWith(prefix),
      exportData() {
        // La date et les repères de consultation servent à chercher.cjs. L’import les ignore.
        return JSON.stringify({format:"uchi-selection",version:1,exportedAt:new Date().toISOString(),
          consultations:Object.fromEntries(consultations),
          searches:[...searches].map(([name,criteria]) => ({name,criteria})),
          favorites:[...favorites.values()],hidden:[...hidden.values()]},null,2);
      },
      importData(text) {
        const bundle = decode(text);
        const changes = [
          ...bundle.searches.map(s => ({kind:"r", key:s.name, value:s.criteria})),
          ...bundle.favorites.map(f => ({kind:"f", key:f.id, value:keepNote(f)})),
          ...(partage ? bundle.favorites.map(f => ({kind:"p", key:f.id, value:changement("ajouter")})) : []),
          ...bundle.hidden.map(h => ({kind:"h", key:h.id, value:h})),
          ...(partage ? bundle.hidden.map(h => ({kind:"m", key:h.id, value:changement("ajouter")})) : [])
        ];
        if (storage) {
          // Si le quota est atteint en cours d'import, garder la sauvegarde
          // précédente sur disque et rendre l'import complet disponible en session.
          const written = [];
          try {
            for (const change of changes) {
              const key = prefix + change.kind + "." + change.key;
              const previous = storage.getItem(key);
              storage.setItem(key,JSON.stringify(change.value));
              written.push({key,previous});
            }
          } catch {
            try {
              for (const {key,previous} of written.reverse()) {
                if (previous === null) storage.removeItem(key);
                else storage.setItem(key,previous);
              }
            } catch { /* Le navigateur peut avoir entièrement désactivé le stockage. */ }
            storage = null;
          }
        }
        for (const {kind,key,value} of changes) entries[kind].set(key,value);
        return bundle;
      }
    };
  }
  return {open, webLink, decode, cleanConsultation};
})();
