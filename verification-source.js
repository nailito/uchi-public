"use strict";

window.UchiVerificationSource = (() => {
  const date = new Intl.DateTimeFormat("fr-FR", {
    day:"numeric", month:"long", year:"numeric", timeZone:"Europe/Paris"
  });
  const time = new Intl.DateTimeFormat("fr-FR", {
    hour:"2-digit", minute:"2-digit", hourCycle:"h23", timeZone:"Europe/Paris"
  });
  const labels = {
    displayed:"fiche affichée",
    expired:"expiration signalée",
    withdrawn:"retrait signalé",
    impossible:"vérification impossible",
  };
  const observationLabels = {
    displayed:"fiche affichée",
    withdrawn:"expiration ou retrait indiqué",
  };
  const verificationKey = "uchi.source-verification.";
  const observationKey = "uchi.source-observation.";

  function figaro(value) {
    try {
      const url = new URL(value);
      if (url.protocol !== "https:" || url.port || url.username || url.password) return null;
      const path = decodeURIComponent(url.pathname);
      const immobilier = url.hostname === "immobilier.lefigaro.fr";
      const reference = immobilier ? path.match(/^\/annonces\/annonce-(\d+)\.html$/) :
        url.hostname === "proprietes.lefigaro.fr" ? path.match(/^\/location\/[a-z\d+._-]+\/(\d+)\/?$/i) : null;
      if (!reference) return null;
      return {
        url:url.origin + url.pathname, key:url.hostname + "/" + reference[1],
        publisher:immobilier ? "Figaro Immobilier" : "Propriétés Le Figaro",
      };
    } catch {
      return null;
    }
  }

  function sourceFor(item) {
    const href = window.UchiSelectionLocale.webLink(item.sourceUrl || (item.origin && item.url));
    if (!href) return null;
    const supported = figaro(href);
    if (supported) return {...supported, href, checkable:true};
    return {href, key:href, publisher:item.origin || item.source || new URL(href).hostname};
  }

  function normalized(value) {
    return value.normalize("NFD").replace(/\p{M}/gu,"").replace(/[’']/g,"'")
      .toLowerCase().replace(/\s+/g," ").trim();
  }

  function pageText(container) {
    const walker = document.createTreeWalker(container,NodeFilter.SHOW_TEXT);
    const parts = [];
    while (walker.nextNode()) parts.push(walker.currentNode.nodeValue);
    return normalized(parts.join(" "));
  }

  function classify(html, source, status, fromFile = false) {
    if (typeof html !== "string" || !html || html.length > 3_000_000) return "impossible";
    // Le contenu du template reste inerte et ne rejoint jamais la page d’Uchi.
    const template = document.createElement("template");
    template.innerHTML = html;
    const fragment = template.content;
    const urls = Array.from(fragment.querySelectorAll("link[rel=canonical],meta[property='og:url']"),
      node => node.getAttribute("href") || node.getAttribute("content"));
    const savedURL = html.slice(0,2000).match(/<!--\s*saved from url=\(\d+\)([^\s]+)\s*-->/i);
    if (savedURL) urls.push(savedURL[1]);
    const references = urls.map(figaro).filter(Boolean);
    if ((fromFile && !references.length) || references.some(ref => ref.key !== source.key)) return "impossible";

    fragment.querySelectorAll("script,style,noscript,template,nav,footer,[hidden],[aria-hidden=true]")
      .forEach(node => node.remove());
    const visible = pageText(fragment);
    if (/\b(?:cette annonce|l'annonce)\s+(?:a expire|est expiree)\b/.test(visible)) return "expired";
    if (/\b(?:cette annonce|l'annonce|ce bien)\s+(?:a ete (?:retiree?|supprimee?|desactivee?)|n'est plus (?:disponible|en ligne|diffusee?))\b/.test(visible)) {
      return "withdrawn";
    }
    const main = fragment.querySelector("main,[role=main]") || fragment;
    const text = main === fragment ? visible : pageText(main);
    const title = normalized(main.querySelector("h1")?.textContent || "");
    const heading = /\b(?:appartement|studio|duplex|maison|chambre|loft|penthouse|villa)\b/.test(title);
    const details = /description|caracteristiques|informations.cles du bien|reference de l'annonce/.test(text);
    const contact = /contacter|envoyer un message|voir le (?:numero|telephone)|demander plus d'informations/.test(text);
    return status === 200 && heading && details && contact && /\d[\d .,]*\s*€/.test(text)
      ? "displayed" : "impossible";
  }

  function create() {
    const dialog = document.getElementById("source-check");
    const find = id => document.getElementById("source-check-" + id);
    const status = find("status"), help = find("help"), manual = find("manual");
    const open = find("link"), info = find("info"), retry = find("retry"), upload = find("file");
    const form = find("observation"), observationStatus = find("observation-status");
    const choice = form.elements.namedItem("observation"), clear = find("observation-clear");
    const pending = new Set(), memory = new Map();
    const automatic = false;
    let active, editing;

    function read(key) {
      if (memory.has(key)) return memory.get(key);
      try {
        return JSON.parse(localStorage.getItem(key));
      } catch {
        return null;
      }
    }

    function write(key, value) {
      try {
        if (value === null) localStorage.removeItem(key);
        else localStorage.setItem(key,JSON.stringify(value));
        memory.delete(key);
      } catch {
        memory.set(key,value);
      }
    }

    function when(iso) {
      const instant = new Date(iso);
      const parts = time.formatToParts(instant);
      return date.format(instant) + " à " + parts.find(part => part.type === "hour").value +
        " h " + parts.find(part => part.type === "minute").value;
    }

    function label(source) {
      const {known, attempt} = read(verificationKey + source.key) || {};
      const latest = known || attempt;
      const result = latest
        ? labels[latest.status] + " le " + when(latest.at)
        : "pas encore vérifiée";
      const failed = known && attempt?.status === "impossible"
        ? " · vérification impossible le " + when(attempt.at) : "";
      return source.publisher + " · " + result + failed;
    }

    function observationLine(source) {
      const entry = read(observationKey + source.key);
      return entry ? source.publisher + " · " + observationLabels[entry.status] +
        " le " + when(entry.at) + " · observation personnelle" : "";
    }

    function setObservationLine(node, line) {
      node.textContent = line;
      node.hidden = !line;
    }

    function render(source) {
      const line = source.checkable ? label(source) : "";
      const observation = observationLine(source);
      for (const widget of document.querySelectorAll("[data-checked-source]")) {
        if (widget.dataset.checkedSource === source.key) widget.textContent = line;
      }
      for (const widget of document.querySelectorAll("[data-observed-source]")) {
        if (widget.dataset.observedSource === source.key) setObservationLine(widget,observation);
      }
      if (active?.key !== source.key) return;
      const checking = pending.has(source.key);
      const {known, attempt} = read(verificationKey + source.key) || {};
      status.hidden = editing;
      status.textContent = checking ? source.publisher + " · vérification en cours…" : line;
      setObservationLine(observationStatus,observation);
      form.hidden = !editing;
      clear.hidden = !observation;
      retry.hidden = editing || !automatic;
      retry.disabled = checking;
      upload.disabled = checking;
      help.textContent = !automatic
        ? "Le contrôle automatique fonctionne quand Uchi est ouvert sur le Mac avec Uchi.app."
        : !checking && attempt?.status === "impossible" ? "Le diffuseur n’a pas fourni de fiche vérifiable à Uchi." : "";
      help.hidden = editing || !help.textContent;
      manual.hidden = editing || checking || (automatic && attempt?.status !== "impossible");
      info.hidden = editing ? read(observationKey + source.key)?.status !== "displayed" : known?.status !== "displayed";
    }

    function save(source, result, observedAt = new Date(), imported = false) {
      const key = verificationKey + source.key;
      const record = read(key) || {};
      const known = record.known;
      if (imported && result !== "impossible" && known && observedAt < new Date(known.at)) {
        if (active?.key === source.key && !editing) {
          help.hidden = false;
          help.textContent = "Cette page a été enregistrée avant le dernier contrôle connu.";
        }
        return;
      }
      const entry = {status:result,at:observedAt.toISOString()};
      write(key,{attempt:entry,known:result === "impossible" ? known : entry});
      render(source);
    }

    async function check(source) {
      if (pending.has(source.key)) return;
      pending.add(source.key);
      render(source);
      let result = "impossible";
      try {
        const response = await fetch("/api/verifier-source",{
          method:"POST", headers:{"Content-Type":"application/json"},
          body:JSON.stringify({url:source.url}), signal:AbortSignal.timeout?.(15000)
        });
        if (response.ok) {
          const page = await response.json();
          result = classify(page.html,source,page.status);
        }
      } catch {}
      pending.delete(source.key);
      save(source,result);
    }

    function show(source, observe) {
      active = source;
      editing = observe;
      find("title").textContent = editing ? "Noter ce que j’ai vu" : "Fiche d’origine";
      open.href = source.href;
      open.textContent = "Ouvrir sur " + source.publisher;
      form.reset();
      if (editing) choice.value = read(observationKey + source.key)?.status || "";
      dialog.showModal();
      render(source);
      if (!editing && automatic) check(source);
    }

    find("close").onclick = () => dialog.close();
    retry.onclick = () => check(active);
    form.onsubmit = event => {
      event.preventDefault();
      if (!editing || !Object.hasOwn(observationLabels,choice.value)) return;
      write(observationKey + active.key,{status:choice.value,at:new Date().toISOString()});
      render(active);
    };
    clear.onclick = () => {
      if (!editing) return;
      write(observationKey + active.key,null);
      form.reset();
      render(active);
      form.querySelector("input").focus();
    };
    upload.onchange = async () => {
      const file = upload.files[0], source = active;
      upload.value = "";
      if (!file || !source) return;
      let result = "impossible";
      try {
        if (file.size <= 3_000_000) result = classify(await file.text(),source,200,true);
      } catch {}
      save(source,result,result === "impossible" ? new Date() : new Date(file.lastModified),true);
      if (active?.key === source.key && !editing && result === "impossible") {
        help.hidden = false;
        help.textContent = "Le fichier ne permet pas de vérifier la fiche choisie.";
      }
    };

    function action(text, select) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = text;
      button.setAttribute("aria-haspopup","dialog");
      button.onclick = select;
      return button;
    }

    return (item, originalLink) => {
      const source = sourceFor(item);
      if (!source) return originalLink || document.createDocumentFragment();
      const group = document.createElement("div");
      group.className = "source-check-widget";
      const actions = document.createElement("div");
      actions.className = "source-link-actions";
      if (originalLink) actions.append(originalLink);
      actions.append(action("Noter ce que j’ai vu",() => show(source,true)));
      const observation = document.createElement("small");
      observation.dataset.observedSource = source.key;
      setObservationLine(observation,observationLine(source));
      group.append(actions,observation);
      if (source.checkable) {
        actions.append(action("Vérifier la fiche d’origine",() => show(source,false)));
        const note = document.createElement("small");
        note.dataset.checkedSource = source.key;
        note.textContent = label(source);
        group.append(note);
      }
      return group;
    };
  }

  return {create};
})();
