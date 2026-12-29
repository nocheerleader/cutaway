"use strict";
const $ = selector => document.querySelector(selector);
const $$ = selector => document.querySelectorAll(selector);
const paths = {
  laptop: "M4 17V5a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v12M2 17h20l-1 3H3z",
  arrow: "M4 12h16m-7-7 7 7-7 7", left: "M20 12H4m7-7-7 7 7 7",
  plus: "M5 12h14M12 5v14", library: "M3 4v16M8 4v16M13 4v16M17 4l4 16",
  link: "m9 15 6-6m-2 8-2.6 2.6A4.95 4.95 0 0 1 3.4 12.6L6 10m5-3 2.6-2.6a4.95 4.95 0 1 1 7 7L18 14",
  picture: "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM3 17l5-5 4 4 4-5 5 5M13 8a1 1 0 1 1-2 0 1 1 0 1 1 2 0",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  search: "M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0ZM16 16l5 5",
  external: "M6 18 18 6M7 6h11v11", play: "M6 4v16l13-8Z",
  hide: "M5 5l14 14M5 19 19 5",
  trash: "M3 6h18M9 6V3h6v3M5 6l1 14q0 1 1 1h10q1 0 1-1l1-14M10 10v7m4-7v7",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}
$$("[data-icon]").forEach(el => el.replaceWith(icon(el.dataset.icon)));
function node(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
}
function time(seconds) {
  const n = Math.floor(seconds);
  const pad = x => String(x).padStart(2, "0");
  return (n >= 3600 ? Math.floor(n/3600) + ":" : "") + pad(Math.floor(n/60) % 60) + ":" + pad(n % 60);
}
function file(id, name) { return "/library/" + id + "/" + name; }
async function load(url, opts) {
  const response = await fetch(url, opts);
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw Error(data?.message || "Couldn't open the page. Check that Cutaway is running.");
  return data;
}
function warning(message, target="#error") {
  $(target).hidden = !message;
  $(target).textContent = message || "";
}

let pages = [], page, level, hidden, making = false;
function drawLibrary() {
  const shelf = $("#pages");
  shelf.replaceChildren();
  $("#total").textContent = pages.length;
  $("#search-wrap").hidden = pages.length < 2;
  if (pages.length < 2) $("#search").value = "";
  const query = $("#search").value.trim().toLowerCase();
  for (const item of pages) {
    if (!(item.title + " " + item.channel).toLowerCase().includes(query)) continue;
    const link = node("a", "entry");
    link.href = "#page/" + item.id;
    const cover = node("div", "cover");
    const img = node("img");
    img.loading = shelf.children.length < 3 ? "eager" : "lazy";
    img.alt = "";
    img.src = file(item.id, item.cover);
    cover.append(img, node("span", "duration", time(item.duration)));
    const info = node("div", "info");
    info.append(node("h3", "", item.title), node("div", "", item.channel + "  ·  " + item.track));
    const arrow = node("span", "circle");
    arrow.append(icon("arrow"));
    link.append(cover, info, arrow);
    const remove = node("button", "delete-page");
    remove.type = "button";
    remove.title = "Delete from library";
    remove.setAttribute("aria-label", "Delete " + item.title + " from library");
    remove.append(icon("trash"));
    remove.onclick = () => confirmDelete(item, remove);
    const row = node("div", "library-row");
    row.append(link, remove);
    shelf.append(row);
  }
  if (!shelf.children.length) shelf.append(node("p", "empty", pages.length ? "No matching pages." : "Your first page will appear here."));
}
$("#search").oninput = drawLibrary;

const dialog = $("#delete-dialog");
const cancelDelete = $("#delete-cancel");
const deleteButton = $("#delete-confirm");
cancelDelete.onclick = () => dialog.close();
dialog.oncancel = event => { if (deleteButton.disabled) event.preventDefault(); };
function confirmDelete(item, trigger) {
  $("#delete-title").textContent = item.title;
  warning("", "#delete-error");
  deleteButton.onclick = async () => {
    deleteButton.disabled = cancelDelete.disabled = true;
    try {
      await load("/api/library/" + item.id, {method: "DELETE", headers: {"X-Cutaway": "1"}});
      try { localStorage.removeItem("view-" + item.id); } catch {}
      const index = [...$$(".delete-page")].indexOf(trigger);
      pages = pages.filter(p => p.id !== item.id);
      dialog.close();
      drawLibrary();
      const links = $$(".entry");
      (links[index] || links[links.length - 1] || (pages.length ? $("#search") : $("#url"))).focus();
    } catch (err) {
      warning(err.message, "#delete-error");
    } finally {
      deleteButton.disabled = cancelDelete.disabled = false;
    }
  };
  dialog.showModal();
}

function setLocal(local) {
  $("#files").hidden = !local;
  $("#link-input").hidden = local;
  $("#url").required = !local;
  $("#video").required = $("#captions").required = local;
  $("#switch").textContent = local ? "Use a YouTube link" : "Use local files";
  $("#hint").textContent = local ? "Pair your video with a VTT or SRT file." : "Use a public video with captions.";
  warning();
}
$("#switch").onclick = () => setLocal($("#files").hidden);
function busy(value) {
  making = value;
  $("#progress").hidden = !value;
  $("#convert").hidden = value;
}
async function monitor() {
  for (;;) {
    const state = await load("/api/status");
    if (state.state !== "working") {
      if (state.state !== "ready") throw Error(state.message || "Conversion stopped. Please try again.");
      busy(false);
      $("#convert").reset();
      $("#search").value = "";
      setLocal(false);
      location.hash = "page/" + state.id;
      return;
    }
    $("#phase").textContent = state.message;
    $("#bar").value = state.percent;
    $("#pct").textContent = state.percent + "%";
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}
$("#convert").onsubmit = async event => {
  event.preventDefault();
  if (making) return;
  warning();
  const local = !$("#files").hidden;
  const headers = {"X-Cutaway":"1"};
  let body = $("#url").value.trim();
  if (local) {
    const video = $("#video").files[0], subs = $("#captions").files[0];
    headers["X-Caption-Length"] = String(subs.size);
    headers["X-Video-Title"] = encodeURIComponent(video.name.replace(/\.[^.]+$/, ""));
    body = new Blob([subs, video]);
  }
  busy(true);
  $("#phase").textContent = "Preparing your video";
  $("#pct").textContent = "";
  $("#bar").removeAttribute("value");
  try {
    await load(local ? "/api/local" : "/api/youtube", { method:"POST", headers, body });
    await monitor();
  } catch (err) {
    busy(false);
    warning(err.message);
  }
};

function sourceLink(label, sec, cls) {
  const el = node(page.url ? "a" : "span", cls, label);
  if (page.url) {
    el.href = page.url + (sec === null ? "" : "&t=" + Math.floor(sec) + "s");
    el.target = "_blank";
    el.rel = "noopener noreferrer";
    el.title = sec === null ? "Open on YouTube" : "Watch from " + time(sec);
  }
  return el;
}
function heading() {
  const meta = node("div", "meta");
  const channel = sourceLink(page.channel, null);
  if (page.url) channel.append(icon("external"));
  const words = page.cues.reduce((sum, c) => sum + c.text.split(/\s+/).length, 0);
  meta.append(channel, node("span", "", time(page.duration)), node("span", "", words.toLocaleString() + " words"), node("span", "", page.track));
  $("#heading").replaceChildren(node("h1", "", page.title), meta);
}
function paragraphs(cues) {
  const blocks = [];
  let last;
  for (const cue of cues) {
    const prev = blocks.at(-1);
    const separate = !last || cue.start - last.end >= 1.5 || prev.text.length >= 390 ||
      (prev.text.length > 145 && /[.!?…]["”’']?$/.test(last.text)) || /^(\[|\(|>>)/.test(cue.text);
    if (separate) blocks.push({...cue});
    else prev.text += " " + cue.text;
    last = cue;
  }
  return blocks;
}
function group(cues, pictures) {
  const groups = pictures.map(frame => ({frame, cues:[]}));
  if (!groups.length) return [{cues}];
  // Assign each caption exactly once, independent of how many frames survive.
  let pos = 0;
  for (const cue of cues) {
    while (pos + 1 < groups.length && groups[pos+1].frame.at <= cue.start + Math.min(.6, (cue.end-cue.start)/2)) pos++;
    groups[pos].cues.push(cue);
  }
  return groups;
}
function picture(frame) {
  const figure = node("figure");
  const link = sourceLink("", frame.at, "still");
  const img = node("img");
  img.alt = page.title + " at " + time(frame.at);
  img.src = file(page.id, frame.file);
  img.loading = "lazy";
  const stamp = node("span", "stamp", time(frame.at));
  if (page.url) stamp.prepend(icon("play"));
  link.append(img, stamp);
  const hide = node("button", "remove");
  hide.title = "Hide this still";
  hide.setAttribute("aria-label", "Hide still at " + time(frame.at));
  hide.append(icon("hide"));
  hide.onclick = () => {
    const row = figure.parentNode;
    const before = row.getBoundingClientRect().top;
    const cue = row.querySelector(".para")?.dataset.at;
    hidden.add(frame.file);
    drawStory();
    const anchor = cue && $('.para[data-at="' + cue + '"]');
    if (anchor) window.scrollBy(0, anchor.getBoundingClientRect().top - before);
  };
  figure.append(link, hide);
  return figure;
}
function drawStory() {
  const pictures = page.frames.filter(f => f.level <= level && !hidden.has(f.file));
  const story = $("#story");
  story.replaceChildren();
  story.className = pictures.length ? "" : "text-only";
  for (const block of group(page.cues, pictures)) {
    const row = node("section", "moment");
    if (block.frame) row.append(picture(block.frame));
    const text = node("div", "passage");
    for (const paragraph of paragraphs(block.cues)) {
      const p = node("div", "para");
      p.dataset.at = paragraph.start;
      p.append(sourceLink(time(paragraph.start), paragraph.start, "time"), node("p", "", paragraph.text));
      text.append(p);
    }
    if (block.cues.length) row.append(text);
    else row.classList.add("silent");
    story.append(row);
  }
  $("#count").textContent = pictures.length + (pictures.length === 1 ? " still" : " stills");
  $("#restore").hidden = !hidden.size;
  $$("[data-level]").forEach(btn => btn.setAttribute("aria-pressed", Number(btn.dataset.level) === level));
  try {
    localStorage.setItem("view-" + page.id, JSON.stringify({level, hidden:[...hidden]}));
  } catch { /* The reader also works with browser storage disabled. */ }
}
$$("[data-level]").forEach(btn => btn.onclick = () => { level = Number(btn.dataset.level); drawStory(); });
$("#restore").onclick = () => { hidden.clear(); drawStory(); };
$("#top").onclick = () => window.scrollTo(0, 0);

async function embed(img) {
  const response = await fetch(img.src);
  if (!response.ok) throw Error("Couldn't save one of the stills.");
  const blob = await response.blob();
  img.src = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
  img.removeAttribute("loading");
}
$("#export").onclick = async () => {
  const btn = $("#export");
  warning("", "#read-error");
  btn.disabled = true;
  btn.querySelector("span").textContent = "Saving…";
  try {
    const doc = document.implementation.createHTMLDocument(page.title);
    doc.documentElement.lang = "en";
    doc.head.prepend(document.querySelector("meta[charset]").cloneNode());
    doc.head.append(document.querySelector("meta[name=viewport]").cloneNode());
    const main = node("main", "wrap offline");
    main.append(node("div", "logo", "Cutaway"), $("#heading").cloneNode(true), $("#story").cloneNode(true));
    main.querySelectorAll("button").forEach(btn => btn.remove());
    const images = [...main.querySelectorAll("img")];
    const name = page.title.replace(/[<>:"/\\|?*\x00-\x1F]/g, "-").slice(0, 110) || "Cutaway";
    const css = await fetch("/style.css");
    if (!css.ok) throw Error("Couldn't load the print styles.");
    const styles = await css.text();
    for (let i=0; i<images.length; i+=6) await Promise.all(images.slice(i, i+6).map(embed));
    doc.body.append(main);
    // Insert the standalone stylesheet into the saved text only.
    const html = doc.documentElement.outerHTML.replace("</head>", () => "<style>" + styles + "</style></head>");
    const url = URL.createObjectURL(new Blob(["<!doctype html>", html], {type:"text/html;charset=utf-8"}));
    const link = node("a");
    link.href = url;
    link.download = name + ".html";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (err) { warning(err.message, "#read-error"); }
  finally {
    btn.disabled = false;
    btn.querySelector("span").textContent = "Save HTML";
  }
};

async function route() {
  const match = location.hash.match(/^#page\/([a-f0-9]{32})$/);
  warning();
  warning("", "#read-error");
  $("#reader").hidden = $("#nav").hidden = !match;
  $("#home").hidden = $("#local").hidden = Boolean(match);
  document.title = "Cutaway";
  window.scrollTo(0, 0);
  try {
    if (match) {
      const data = await load(file(match[1], "page.json"));
      if (location.hash !== match[0]) return;
      page = data;
      document.title = page.title + " · Cutaway";
      let prefs;
      try { prefs = JSON.parse(localStorage.getItem("view-" + page.id)); } catch {}
      level = prefs?.level ?? 2;
      hidden = new Set(prefs?.hidden || []);
      heading();
      drawStory();
    } else {
      if (location.hash === "#new") {
        setLocal(false);
        $("#url").focus();
      }
      pages = await load("/api/library");
      drawLibrary();
      if (!making && (await load("/api/status")).state === "working" && !making) {
        busy(true);
        try { await monitor(); } finally { busy(false); }
      }
    }
  } catch (err) {
    if (match) {
      $("#heading").replaceChildren();
      $("#story").replaceChildren();
      $("#reader").hidden = $("#nav").hidden = true;
      $("#home").hidden = $("#local").hidden = false;
      location.hash = "library";
    }
    warning(err.message);
  }
}
window.addEventListener("hashchange", route);
route();
