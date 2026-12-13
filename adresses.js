"use strict";

window.UchiAdresses = (() => {
  const aliases = new Map(Object.entries({
    r:"rue", av:"avenue", ave:"avenue", bd:"boulevard", boul:"boulevard",
    pl:"place", imp:"impasse", sq:"square", all:"allee", fg:"faubourg", st:"saint", ste:"sainte"
  }));
  const common = new Set(["a","au","aux","de","des","du","d","en","et","la","le","les","l"]);
  const suffixes = new Map([["bis","b"],["ter","t"],["quater","q"]]);
  const dataUrl = new URL("assets/adresses-paris.js", document.currentScript?.src || document.baseURI).href;
  let index, loading;

  function normalize(value) {
    return value.toLowerCase().replace(/œ/g,"oe").replace(/æ/g,"ae")
      .normalize("NFD").replace(/[\u0300-\u036f]/g,"")
      .replace(/[^a-z0-9]+/g," ").trim();
  }
  function words(value) {
    return value.split(" ").filter(Boolean).map(word => aliases.get(word) || word);
  }

  function queryParts(value) {
    let text = normalize(value), postal = "", district = 0;
    text = text.replace(/\b\d{5}\b/g, code => { postal = code; return " "; });
    text = text.replace(/\bparis\s+(\d{1,2})(?:er|eme|e)?(?:\s+arr(?:ondissement)?)?\b(?=\s*$)/,
      (_,n) => { district = Number(n); return " "; });
    text = text.replace(/(?:^|\s)(\d{1,2})(?:er|eme|e)(?:\s+arr(?:ondissement)?)?(?:\s+(?:de\s+)?paris)?\s*$/,
      (_,n) => { district = Number(n); return " "; });
    text = text.trim().replace(/^paris\s+/,"");
    if (!/\bde\s+paris$/.test(text)) text = text.replace(/\s+paris$/,"");
    const house = /^(\d+)([a-z][a-z0-9]*)?(?:\s+|$)/.exec(text);
    let houseKey = "";
    if (house) {
      text = text.slice(house[0].length).trim();
      let suffix = house[2] || "";
      if (!suffix) {
        const rep = /^(bis|ter|quater|[a-z](?:\d+)?)(?=\s)/.exec(text);
        // « r » est aussi l’abréviation de « rue ».
        if (rep && rep[1] !== "r") { suffix = rep[1]; text = text.slice(rep[0].length).trim(); }
      }
      houseKey = Number(house[1]) + (suffixes.get(suffix) || suffix).toUpperCase();
    }
    const tokens = words(text);
    return {postal,district,houseKey, tokens:tokens.filter(t => !common.has(t)),full:tokens.join(" ")};
  }

  function loadData() {
    if (window.UchiAdressesParis) return Promise.resolve(window.UchiAdressesParis);
    if (!loading) loading = new Promise((resolve,reject) => {
      const script = document.createElement("script");
      script.src = dataUrl;
      const finish = () => {
        script.remove();
        if (window.UchiAdressesParis?.streets) resolve(window.UchiAdressesParis);
        else reject(new Error("Index des adresses indisponible."));
      };
      script.onload = script.onerror = finish;
      document.head.append(script);
    }).finally(() => { loading = undefined; });
    return loading;
  }

  function match(street, query) {
    if (street.full === query.full) return 0;
    if (street.full.startsWith(query.full + " ")) return 1;
    if (street.full.startsWith(query.full)) return 2;
    if (street.full.includes(" " + query.full)) return 3;
    if (!query.tokens.every(token => street.tokens.some(word => word.startsWith(token)))) return Infinity;
    return query.tokens.every(token => street.tokens.includes(token)) ? 4 : 5;
  }

  function result(record, number, lat, lon, kind) {
    const [street,postcode] = record;
    const prefix = number ? number + " " : "";
    return {label:prefix + street + ", " + postcode + " Paris",street,postcode,number,kind,
      lat:lat / 1e6,lon:lon / 1e6};
  }

  async function search(value) {
    const q = queryParts(typeof value === "string" ? value : "");
    if (q.full.length < 2 || !q.tokens.length) return [];
    if (!index) {
      const data = await loadData();
      index ??= data.streets.map(record => {
        const tokens = words(normalize(record[0]));
        return {record,tokens,full:tokens.join(" ")};
      });
    }
    const candidates = [];
    for (const street of index) {
      const code = street.record[1];
      if ((q.postal && q.postal !== "75000" && code !== q.postal) ||
          (q.district && Number(code.slice(-2)) !== q.district)) continue;
      const rank = match(street,q);
      if (Number.isFinite(rank)) candidates.push({rank,record:street.record});
    }
    candidates.sort((a,b) => a.rank-b.rank || b.record[4].length-a.record[4].length ||
      a.record[0].localeCompare(b.record[0],"fr") || a.record[1].localeCompare(b.record[1]));
    const hits = [];
    for (const {rank,record} of candidates) {
      if (candidates[0].rank === 0 && rank > 0) break;
      const [, ,lat0,lon0,houses] = record;
      if (!q.houseKey) hits.push(result(record,"",lat0,lon0,"street"));
      else {
        for (let i=0; i<houses.length; i+=3) {
          const key = String(houses[i]);
          if (key !== q.houseKey) continue;
          const number = key.replace(/^(\d+)([A-Z])/, "$1 $2");
          hits.push(result(record,number,lat0+houses[i+1],lon0+houses[i+2],"address"));
        }
      }
      if (hits.length >= 8) break;
    }
    return hits.slice(0,8);
  }

  return {search};
})();
