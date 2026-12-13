"use strict";

window.UchiPersonnel = (() => {
  const byId = id => document.getElementById(id);
  const observationDate = new Intl.DateTimeFormat("fr-FR", {dateStyle:"long",timeZone:"Europe/Paris"});
  function node(tag,text,className) {
    const element = document.createElement(tag);
    if (text != null) element.textContent=text;
    if (className) element.className=className;
    return element;
  }

  function create({readSearch,applySearch,listings,metroNote,tracking = {},sourceVerification,typeBadge,advertButton,releves,partage = false,
    onHiddenChange = () => {}, onConsultationChange = () => {}}) {
    const H = window.UchiLogements;
    const store = window.UchiSelectionLocale.open(() => window.localStorage,{partage});
    store.seedConsultations(releves);
    const live = new Map(listings.map(item => [item.id,item]));
    const dialog = byId("perso-dialog"), select = byId("perso-select");
    const status = text => { byId("perso-status").textContent=text; };
    const panes = ["searches","favorites","hidden"];
    let activePane = "searches";

    function syncStorage() {
      byId("perso-storage").textContent = [
        {fait:"Favoris et annonces masquées synchronisés entre tes appareils.",
          echec:"Favoris et annonces masquées pas encore tous synchronisés. Nouvel essai à la prochaine ouverture."}[etatPartage],
        !store.persistent ? "Stockage local indisponible. Exporte ta sélection pour la retrouver après fermeture." :
          etatPartage === "fait" ? "Notes et recherches conservées dans ce navigateur." :
          "Sélection conservée dans ce navigateur."
      ].filter(Boolean).join(" ");
    }
    let etatPartage = null, partageEnCours = null, partageARefaire = false;
    // Renvoie vrai si les autres appareils ont changé cette liste.
    async function echanger(liste) {
      const envoi = store.aEnvoyer(liste), corps = JSON.stringify({changements:envoi});
      const reponse = await fetch(location.origin+"/api/"+liste,{method:"POST",headers:{"Content-Type":"application/json"},
        body:corps,cache:"no-store",keepalive:corps.length < 15_000,signal:AbortSignal.timeout?.(15000)});
      if (!reponse.ok) throw Error("HTTP "+reponse.status);
      return store.recevoir(liste,(await reponse.json())[liste],envoi);
    }
    async function echangerSelection() {
      // L’échec d’une liste n’empêche pas l’autre d’être à jour.
      const [favoris,masquees] = await Promise.allSettled([echanger("favoris"),echanger("masquees")]);
      if (favoris.value) syncFavorites();
      if (masquees.value) { syncHidden(); onHiddenChange(); }
      // Une note en cours de saisie reste ouverte.
      if ((favoris.value || masquees.value) && dialog.open && activePane === "favorites" &&
          !byId("perso-favorites").querySelector("details[open]")) compare();
      etatPartage = favoris.status === "fulfilled" && masquees.status === "fulfilled" ? "fait" : "echec";
      syncStorage();
    }
    function partager() {
      if (!partage) return;
      if (partageEnCours) { partageARefaire = true; return; }
      partageEnCours = echangerSelection().finally(() => {
        partageEnCours = null;
        if (partageARefaire) { partageARefaire = false; partager(); }
      });
    }
    function syncSearches(selected = select.value) {
      select.replaceChildren(...[...store.searches.keys()].map(name => new Option(name,name)));
      if (store.searches.has(selected)) select.value=selected;
      for (const id of ["perso-select","perso-apply","perso-consultation","perso-update","perso-delete"]) {
        byId(id).disabled = !store.searches.size;
      }
    }
    function setButton(button) {
      const active=store.favorites.has(button.dataset.favorite);
      button.setAttribute("aria-pressed",String(active));
      button.replaceChildren(node("span",active?"♥":"♡","favorite-symbol"), document.createTextNode(" Favori"));
      button.firstChild.setAttribute("aria-hidden","true");
    }
    function syncFavorites() {
      byId("perso-tab-favorites").textContent = "Favoris ("+store.favorites.size+")";
      for (const button of document.querySelectorAll("button[data-favorite]")) setButton(button);
    }
    function syncHidden() {
      byId("perso-tab-hidden").textContent = "Masquées ("+store.hidden.size+")";
      if (activePane === "hidden") renderHidden();
    }
    function hiddenChanged(id) {
      syncHidden(); syncStorage(); onHiddenChange(id);
    }
    function surface(item) {
      const areas=[];
      if (item.privateArea != null) areas.push(H.number(item.privateArea)+" m² privatifs");
      if (item.totalArea != null) areas.push(H.number(item.totalArea)+" m² au total");
      if (!areas.length) areas.push(item.area != null ? H.number(item.area)+" m² publiés" : "Surface inconnue");
      return areas.join(" · ");
    }
    function favoriteButton(item) {
      const button=node("button",null,"perso-favorite-button");
      button.type="button"; button.dataset.favorite=item.id;
      button.setAttribute("aria-label","Favori pour "+(item.title || H.location(item)));
      setButton(button);
      button.onclick=() => {
        if (store.favorites.has(item.id)) store.unfavorite(item.id);
        else store.favorite(item);
        syncFavorites(); syncStorage(); partager();
      };
      return button;
    }
    function hideButton(item) {
      const button=node("button","Masquer","perso-hide");
      button.type="button";
      button.setAttribute("aria-label","Masquer "+(item.title || H.location(item)));
      button.onclick=() => { store.hide(item); hiddenChanged(item.id); partager(); };
      return button;
    }
    function listingTitle(item) {
      const title=item.title || H.types[item.type] || "Location";
      const url=window.UchiSelectionLocale.webLink(item.sourceUrl) || window.UchiSelectionLocale.webLink(item.url);
      if (!url) return node("span",title);
      const anchor=node("a",title);
      anchor.href=url; anchor.target="_blank"; anchor.rel="noopener noreferrer";
      return anchor;
    }
    function renderHidden() {
      const container=byId("perso-hidden");
      container.replaceChildren();
      if (!store.hidden.size) {
        container.append(node("p","Aucune annonce masquée."));
        return;
      }
      const list=node("ul",null,"perso-hidden-list");
      for (const [index,saved] of [...store.hidden.values()].entries()) {
        const item=live.get(saved.id) || saved;
        const row=node("li");
        const restore=node("button","Réafficher","perso-restore");
        restore.type="button";
        restore.setAttribute("aria-label","Réafficher "+(item.title || H.location(item)));
        restore.onclick=() => {
          store.unhide(item.id); hiddenChanged(); partager();
          const buttons=container.querySelectorAll(".perso-restore");
          (buttons[Math.min(index,buttons.length-1)] || byId("perso-tab-hidden")).focus();
          status("Annonce réaffichée.");
        };
        row.append(listingTitle(item),restore); list.append(row);
      }
      container.append(list);
    }
    function noteEditor(item,title) {
      const container=node("div",null,"perso-note");
      const preview=node("p",null,"perso-note-text");
      const details=node("details"), toggle=node("summary");
      const form=node("form"), input=node("textarea");
      input.rows=3;
      input.setAttribute("aria-label","Note personnelle pour "+title);
      const save=node("button","Enregistrer","perso-main"), clear=node("button","Effacer la note","perso-clear-note");
      save.type="submit"; clear.type="button";
      const actions=node("div",null,"perso-note-actions");
      actions.append(save,clear); form.append(input,actions);
      details.append(toggle,form); container.append(preview,details);

      function update() {
        const note=store.favorites.get(item.id)?.note || "";
        preview.textContent=note; preview.hidden=!note;
        toggle.textContent=note ? "Modifier la note" : "Ajouter une note";
        clear.hidden=!note; input.value=note;
      }
      function saveNote(note) {
        store.setNote(item.id,note);
        update(); syncStorage();
        details.open=false; toggle.focus();
        status(note.trim() ? "Note enregistrée." : "Note effacée.");
      }
      form.onsubmit=event => { event.preventDefault(); saveNote(input.value); };
      clear.onclick=() => saveNote("");
      update();
      return container;
    }
    function compare() {
      const container=byId("perso-favorites");
      container.replaceChildren();
      if (!store.favorites.size) {
        container.append(node("p","Ajoute un favori depuis une annonce pour le comparer ici."));
        return;
      }
      const table=node("table"), head=table.createTHead().insertRow(), body=table.createTBody();
      for (const label of ["Logement","Loyer","Localisation et métro","Surface et pièces"]) {
        const th=node("th",label); th.scope="col"; head.append(th);
      }
      const items=H.sort([...store.favorites.values()].map(item => live.get(item.id) || item),"price");
      for (const [index,item] of items.entries()) {
        const row=body.insertRow(), identity=node("th");
        identity.scope="row"; row.append(identity);
        const title=item.title || H.types[item.type] || "Location";
        identity.append(typeBadge(item),node("span",title,"perso-title"),advertButton(item),sourceVerification(item));
        identity.append(node("small","Annonceur · "+H.advertiserLabel(item)));
        if (live.has(item.id)) for (const {text} of H.ageNotes(item)) identity.append(node("small",text));
        for (const {label,quote} of H.conditionNotes(item)) identity.append(node("small",label+". « "+quote+" »"));
        if (store.hidden.has(item.id)) identity.append(node("small","Annonce masquée"));
        if (!live.has(item.id)) {
          const availability = tracking.unavailable?.[item.id];
          const label = availability === "withdrawn" ? "Retirée" :
            availability === "absent" || tracking.firstSeen?.[item.id] ? "Absente du dernier relevé" : "Fiche mémorisée";
          identity.append(node("small",label,"perso-archived"));
          const lastSeen = new Date(tracking.lastSeen?.[item.id]);
          if (Number.isFinite(lastSeen.getTime())) {
            identity.append(node("small","Dernière observation le " + observationDate.format(lastSeen)));
          }
        }
        const remove=node("button","Retirer","perso-remove");
        remove.type="button"; remove.setAttribute("aria-label","Retirer des favoris : "+title);
        remove.onclick=() => {
          store.unfavorite(item.id); syncFavorites(); compare(); syncStorage(); partager();
          const buttons=container.querySelectorAll(".perso-remove");
          (buttons[Math.min(index,buttons.length-1)] || byId("perso-tab-favorites")).focus();
        };
        identity.append(remove);
        const price=row.insertCell(), rent=H.rent(item);
        const headline=H.priceLabel(item);
        price.append(node("strong",headline.amount+headline.period));
        if (item.priceNote) price.append(node("small",item.priceNote));
        if (rent.amount != null) price.append(node("small",H.rentLabel(rent)));
        const breakdown=H.rentBreakdown(item);
        if (breakdown) price.append(node("small",breakdown));
        const loc=row.insertCell();
        loc.append(node("span",H.location(item)));
        const station=metroNote(item);
        if (station) loc.append(node("small",station));
        if (!H.mapped(item)) loc.append(node("small","Position non communiquée"));
        else if (!item.exact) loc.append(node("small","Position approximative"));
        const size=row.insertCell(); size.append(node("span",surface(item)),node("small",H.roomLabel(item)));
        const note=body.insertRow().insertCell();
        note.colSpan=4; note.className="perso-note-cell";
        note.append(noteEditor(item,title));
      }
      const scroll=node("div",null,"perso-table-scroll");
      scroll.tabIndex=0; scroll.setAttribute("role","region"); scroll.setAttribute("aria-label","Comparatif des favoris par loyer croissant");
      scroll.append(table); container.append(scroll);
    }
    function showPane(pane) {
      activePane=pane;
      for (const name of panes) {
        byId("perso-"+name).hidden=name !== pane;
        byId("perso-tab-"+name).setAttribute("aria-pressed",String(name === pane));
      }
      if (pane === "favorites") compare();
      if (pane === "hidden") renderHidden();
      status("");
    }
    function refresh() {
      syncSearches(); syncFavorites(); syncHidden(); syncStorage();
      if (dialog.open && activePane === "favorites") compare();
    }
    function reload() {
      const previous=new Set(store.hidden.keys());
      store.read(); store.seedConsultations(releves); refresh();
      if (store.hidden.size !== previous.size || [...previous].some(id => !store.hidden.has(id))) onHiddenChange();
      onConsultationChange();
    }
    byId("perso-open").onclick=() => { dialog.showModal(); reload(); status(""); };
    byId("perso-close").onclick=() => dialog.close();
    for (const pane of panes) byId("perso-tab-"+pane).onclick=() => showPane(pane);
    byId("perso-apply").onclick=() => {
      const criteria=store.searches.get(select.value);
      if (criteria) { applySearch(criteria); dialog.close(); }
    };
    byId("perso-consultation").onclick=() => {
      const name=select.value, criteria=store.searches.get(name);
      if (criteria) { applySearch(criteria,name); dialog.close(); }
    };
    byId("perso-update").onclick=() => {
      store.save(select.value,readSearch()); syncStorage(); status("Critères de « "+select.value+" » mis à jour.");
      onConsultationChange(select.value);
    };
    byId("perso-delete").onclick=() => {
      const name=select.value;
      store.dropSearch(name); syncSearches(); syncStorage(); status("Recherche « "+name+" » supprimée.");
      onConsultationChange(name);
    };
    byId("perso-create").onsubmit=event => {
      event.preventDefault();
      const input=byId("perso-name"), name=input.value.trim();
      if (!name) { status("Indique un nom pour cette recherche."); input.focus(); return; }
      if (store.searches.has(name)) {
        select.value=name; status("Ce nom existe déjà. Tu peux remplacer ses critères avec le bouton prévu."); return;
      }
      store.save(name,readSearch()); store.seedConsultations(releves); syncSearches(name); syncStorage();
      input.value=""; status("Recherche « "+name+" » enregistrée.");
    };
    byId("perso-export").onclick=() => {
      const blob=new Blob([store.exportData()],{type:"application/json"});
      const url=URL.createObjectURL(blob), anchor=node("a");
      anchor.href=url; anchor.download="uchi-selection.json"; document.body.append(anchor);
      anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url),1000);
    };
    byId("perso-import").onclick=() => byId("perso-file").click();
    byId("perso-file").onchange=async event => {
      const input=event.currentTarget, file=input.files[0]; if (!file) return;
      try {
        const bundle=store.importData(await file.text());
        store.seedConsultations(releves);
        refresh(); partager();
        if (bundle.hidden.length) onHiddenChange();
        for (const {name} of bundle.searches) onConsultationChange(name);
        status("Import terminé · "+bundle.searches.length+" recherche(s), "+bundle.favorites.length+" favori(s), "+bundle.hidden.length+" annonce(s) masquée(s).");
      } catch {
        status("Import impossible. Vérifie que le fichier JSON a été exporté depuis Uchi.");
      } finally { input.value=""; }
    };
    window.addEventListener("storage",event => {
      if (store.isStorageKey(event.key)) reload();
    });
    if (partage) {
      document.addEventListener("visibilitychange",() => { if (document.visibilityState === "visible") partager(); });
      window.addEventListener("online",partager);
    }
    refresh(); partager();
    return {favoriteButton,hideButton,hidden:store.hidden,searches:store.searches,consultations:store.consultations,
      get openReview() { return store.openReview; },
      setReview:name => store.setReview(name),
      markConsulted(name,criteria) { store.markConsulted(name,releves,criteria); syncStorage(); }
    };
  }
  return {create};
})();
