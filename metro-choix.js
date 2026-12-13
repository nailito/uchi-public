"use strict";

window.UchiMetroChoix = {
  bind(metro,onChange) {
    const $ = id => document.getElementById(id);
    const panel = $("metro-lines"), station = $("station");
    const walking = $("metro-mode-walk"), radius = $("radius"), minutes = $("metro-walk-minutes");
    const approximate = $("include-approx");
    const names = [...metro.lines.keys()].filter(Boolean).sort((a,b) => a.localeCompare(b,"fr",{numeric:true}));
    const boxes = names.map(name => {
      const label = document.createElement("label");
      const input = document.createElement("input");
      const face = document.createElement("span");
      input.type = "checkbox";
      input.value = name;
      input.setAttribute("aria-label","Ligne " + name);
      face.textContent = name;
      label.append(input,face);
      panel.append(label);
      return input;
    });
    for (const name of [...metro.byName.keys()].sort((a,b) => a.localeCompare(b,"fr"))) {
      station.add(new Option(name,name));
    }

    panel.addEventListener("change",() => {
      station.value = "";
      onChange();
    });
    station.addEventListener("change",() => {
      if (station.value) for (const input of boxes) input.checked = false;
      onChange();
    });
    function updateMode() {
      $("metro-radius-options").hidden = walking.checked;
      $("metro-walk-options").hidden = !walking.checked;
      radius.disabled = walking.checked;
      minutes.disabled = !walking.checked;
    }
    $("metro-mode").addEventListener("change",() => { updateMode(); onChange(); });
    radius.addEventListener("change",onChange);
    approximate.addEventListener("change",onChange);
    minutes.addEventListener("input",onChange);
    const validMinutes = value => value !== "" && value != null && Number.isFinite(Number(value)) && Number(value) >= 0;
    function read() {
      return {lines:boxes.filter(box => box.checked).map(box => box.value),station:station.value,
        metroMode:walking.checked ? "walk" : "radius", radius:walking.checked ? "" : radius.value,
        walkMinutes:walking.checked && validMinutes(minutes.value) ? minutes.value : "",
        includeApprox:approximate.checked};
    }
    function restore(selection = {}) {
      station.value = metro.byName.has(selection.station) ? selection.station : "";
      const targets = Array.isArray(selection.lines) ? selection.lines : [selection.line];
      for (const box of boxes) box.checked = !station.value && targets.includes(box.value);
      walking.checked = selection.metroMode === "walk";
      $("metro-mode-radius").checked = !walking.checked;
      const savedRadius = String(selection.radius ?? "");
      radius.value = Array.from(radius.options).some(option => option.value === savedRadius) ? savedRadius : "";
      minutes.value = validMinutes(selection.walkMinutes) ? String(selection.walkMinutes) : "";
      approximate.checked = selection.includeApprox === true;
      updateMode();
    }
    updateMode();
    return {read,restore,updateMode};
  }
};
