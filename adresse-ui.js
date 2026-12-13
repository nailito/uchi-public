"use strict";

window.UchiRechercheAdresse = {
  bind({onSelect, onClear}) {
    const form = document.getElementById("adresse-recherche");
    const input = document.getElementById("adresse-input");
    const list = document.getElementById("adresse-suggestions");
    const clear = document.getElementById("adresse-effacer");
    const status = document.getElementById("adresse-status");
    let rows = [], active = -1, chosen = null, timer, revision = 0;

    function message(text, visible = false) {
      status.textContent = text;
      status.classList.toggle("adresse-message", visible);
    }

    function dismiss() {
      ++revision;
      clearTimeout(timer);
      rows = [];
      active = -1;
      list.replaceChildren();
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
      message("");
    }

    function reset() {
      dismiss();
      chosen = null;
      input.value = "";
      clear.hidden = true;
      onClear();
    }

    function choose(row) {
      dismiss();
      chosen = row;
      input.value = row.label;
      clear.hidden = false;
      onSelect(row);
      if (window.matchMedia?.("(pointer: coarse)").matches) input.blur();
      message(row.label + (row.kind === "street" ? ", repère de voie affiché." : ", adresse située sur la carte."));
    }

    async function search(first = false) {
      dismiss();
      const request = revision, query = input.value.trim();
      if (query.length < 2) return;
      try {
        const found = await window.UchiAdresses.search(query);
        if (request !== revision) return;
        if (!found.length) {
          message("Aucune adresse trouvée à Paris. Vérifie le numéro ou cherche le nom de la voie.", true);
          return;
        }
        if (first) { choose(found[0]); return; }
        rows = found;
        for (const [index, row] of rows.entries()) {
          const option = document.createElement("li");
          option.id = "adresse-option-" + index;
          option.setAttribute("role", "option");
          option.setAttribute("aria-selected", "false");
          option.dataset.index = String(index);
          const type = document.createElement("small");
          type.textContent = row.kind === "street" ? "Voie" : "Adresse";
          option.append(document.createTextNode(row.label), type);
          list.append(option);
        }
        list.hidden = false;
        input.setAttribute("aria-expanded", "true");
        message(rows.length === 1 ? "Une suggestion disponible." : rows.length + " suggestions disponibles.");
      } catch {
        if (request === revision) message("Les adresses locales sont indisponibles. Appuie sur Entrée pour réessayer.", true);
      }
    }

    function schedule() {
      dismiss();
      clear.hidden = !input.value;
      if (chosen && input.value !== chosen.label) {
        chosen = null;
        onClear();
      }
      if (!chosen && input.value.trim().length >= 2) timer = setTimeout(search, 120);
    }

    function submitSearch() {
      if (rows.length) choose(rows[active >= 0 ? active : 0]);
      else if (chosen) choose(chosen);
      else search(true);
    }

    input.addEventListener("input", event => { if (!event.isComposing) schedule(); });
    input.addEventListener("compositionend", schedule);
    input.addEventListener("focus", () => { if (!chosen && input.value.trim()) schedule(); });
    input.addEventListener("keydown", event => {
      if (event.isComposing) return;
      if (event.key === "Escape") { dismiss(); return; }
      if (event.key === "Enter") { event.preventDefault(); submitSearch(); return; }
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      if (!rows.length) {
        if (input.value.trim().length >= 2) { event.preventDefault(); search(); }
        return;
      }
      event.preventDefault();
      if (active >= 0) list.children[active].setAttribute("aria-selected", "false");
      if (event.key === "ArrowDown") active = (active + 1) % rows.length;
      else active = active <= 0 ? rows.length - 1 : active - 1;
      const option = list.children[active];
      option.setAttribute("aria-selected", "true");
      input.setAttribute("aria-activedescendant", option.id);
      option.scrollIntoView?.({block:"nearest"});
    });
    form.addEventListener("submit", event => {
      event.preventDefault();
      submitSearch();
    });
    list.addEventListener("mousedown", event => event.preventDefault());
    list.addEventListener("click", event => {
      const option = event.target.closest("[role=option]");
      if (option && rows[Number(option.dataset.index)]) choose(rows[Number(option.dataset.index)]);
    });
    clear.addEventListener("click", () => { reset(); input.focus(); });
    form.addEventListener("focusout", event => {
      if (event.relatedTarget && !form.contains(event.relatedTarget)) dismiss();
    });
    document.addEventListener("pointerdown", event => { if (!form.contains(event.target)) dismiss(); });
    return {reset};
  }
};
