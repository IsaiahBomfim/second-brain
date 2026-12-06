"""The Brain graph: an Obsidian-style network in 3D (or flat 2D) you can orbit around.

Uses 3d-force-graph (Three.js / WebGL) and three.js's UnrealBloomPass for a soft glow,
loaded from the jsDelivr CDN. WebGL draws thousands of small nodes smoothly.

Built as a Streamlit custom component (v2), not components.html: v2 lets the graph
tell Python which node you tapped, so the side panel can show it.

Python sends:  the structure (nodes + links, only re-laid-out when `version` changes)
               and a style (colors + faded nodes) that can change on every click.
The browser sends back:  "clicked" = the tapped node id ("" when you close it), and
nothing else: hovering is handled entirely in the browser, so it never reruns the page.
Only ids and short labels go to the browser, never email text.
"""

import streamlit as st

import design

THREE = "https://cdn.jsdelivr.net/npm/three@0.187.0"
LIBS = {
    "graph": "https://cdn.jsdelivr.net/npm/3d-force-graph@1.80.3/+esm",   # built on three 0.187.0
    "three": f"{THREE}/+esm",
    "bloom": f"{THREE}/examples/jsm/postprocessing/UnrealBloomPass.js/+esm",
    "output": f"{THREE}/examples/jsm/postprocessing/OutputPass.js/+esm",   # correct colors after bloom
    "forces": "https://cdn.jsdelivr.net/npm/d3-force-3d@3.0.6/+esm",   # gentle pull to the center
}

HTML = """
<div class="brain-wrap">
  <div class="brain-root"></div>
  <div class="brain-labels"></div>
  <div class="brain-hover"></div>
  <div class="brain-msg">Loading graph…</div>
</div>
"""

CSS = """
:host { display: block; }
/* Fixed size, and nothing inside can change the page's layout or scroll it:
   "contain: strict" walls it off, "overflow: clip" can't be scrolled at all. */
.brain-wrap { position: relative; width: 100%; height: 560px; border-radius: __RADIUS_CARD__;
              border: 1px solid __BORDER__; box-sizing: border-box;
              overflow: clip; contain: strict; overscroll-behavior: contain; background: __BG__; }
.brain-root { position: absolute; inset: 0; }
/* The library's own tooltip and messages: its styles can't reach inside this component,
   so they'd show up as plain text under the graph. We draw our own hover label. */
.brain-root .float-tooltip-kap, .brain-root .scene-nav-info, .brain-root .graph-info-msg {
  display: none !important; }
.brain-hover { position: absolute; left: 0; top: 0; display: none; pointer-events: none; z-index: 2;
               max-width: 60%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
               padding: 4px 8px; border-radius: __RADIUS_SM__; background: __SURFACE_RAISED__;
               border: 1px solid __BORDER_STRONG__; color: __TEXT__;
               font: 500 12px/1.45 __FONT__; }
.brain-labels { position: absolute; inset: 0; pointer-events: none; overflow: hidden; }
.brain-labels span { position: absolute; transform: translate(-50%, 6px); white-space: nowrap;
                     font: 12px/1.45 __FONT__; color: __TEXT_SECONDARY__;
                     text-shadow: 0 0 3px __BG__, 0 0 3px __BG__; }
.brain-labels span.strong { color: __TEXT__; font-weight: 500; }
.brain-msg { position: absolute; top: 0.75rem; left: 0.9rem; font: 13px/1.45 __FONT__;
             color: __TEXT_MUTED__; pointer-events: none; }
"""

JS = """
const LIBS = __LIBS__
const BG = "__BG__"
const LINK = "__CONNECTION__"
const LABEL_DIST = { 3: 110, 2: 140 }   // show labels for nodes this close to the camera
const MAX_LABELS = 24
const instances = new WeakMap()
const touch = window.matchMedia("(pointer: coarse)").matches

// ---- small helpers ----------------------------------------------------------
function mix(hex, toward, t) {            // blend a color toward another (fading)
  const a = parseInt(hex.slice(1), 16), b = parseInt(toward.slice(1), 16)
  const m = s => Math.round(((a >> s) & 255) * (1 - t) + ((b >> s) & 255) * t)
  return `rgb(${m(16)}, ${m(8)}, ${m(0)})`
}

// ---- what's lit: the selected node and its neighbors (others dim) -----------------
function focusSet(inst) {
  if (!inst.selected || !inst.nbrs.has(inst.selected)) return null
  return new Set([inst.selected, ...inst.nbrs.get(inst.selected)])
}

function nodeColor(inst, n) {
  const base = n.color || "__TEXT_MUTED__"
  if (inst.faded.has(n.id)) return mix(base, BG, 0.86)
  if (inst.lit && !inst.lit.has(n.id) && !inst.marked.has(n.id)) return mix(base, BG, 0.8)
  return base
}

function linkColor(inst, l) {
  const s = l.source.id ?? l.source, t = l.target.id ?? l.target
  if (inst.faded.has(s) || inst.faded.has(t)) return mix(LINK, BG, 0.85)
  if (inst.lit) return inst.lit.has(s) && inst.lit.has(t) ? "__LINK_HIGHLIGHT__" : mix(LINK, BG, 0.85)
  return LINK
}

function restyle(inst) {
  inst.lit = focusSet(inst)
  inst.graph.linkOpacity(inst.lit ? 0.45 : 0.2)
  const g = inst.graph
  if (inst.sizesChanged) { inst.sizesChanged = false; g.nodeVal(g.nodeVal()) }
  g.nodeColor(g.nodeColor()).linkColor(g.linkColor())
}

// ---- camera ------------------------------------------------------------------
function flyTo(inst, n, ms = 1400) {
  if (!n || !Number.isFinite(n.x)) return
  const g = inst.graph
  inst.fitted = true              // you chose where to look: don't zoom out when the layout settles
  if (inst.dims === 2) {
    g.cameraPosition({ x: n.x, y: n.y, z: 160 }, { x: n.x, y: n.y, z: 0 }, ms)
  } else {
    const r = Math.hypot(n.x, n.y, n.z) || 1
    const k = 1 + 80 / r
    g.cameraPosition({ x: n.x * k, y: n.y * k, z: n.z * k }, n, ms)
  }
}

// Frame these nodes (default: all), whatever the screen shape. The library's zoomToFit
// can end up inside the graph on a tall, narrow phone screen.
function fit(inst, ids = null, ms = 900) {
  const g = inst.graph, cam = g.camera()
  const pick = ids ? ids.map(id => inst.byId.get(id)) : inst.nodes
  const pts = (pick || []).filter(n => n && Number.isFinite(n.x))
  if (!pts.length || !cam) return
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity]
  for (const n of pts) [n.x, n.y, n.z || 0].forEach((v, k) => { lo[k] = Math.min(lo[k], v); hi[k] = Math.max(hi[k], v) })
  const c = { x: (lo[0] + hi[0]) / 2, y: (lo[1] + hi[1]) / 2, z: inst.dims === 2 ? 0 : (lo[2] + hi[2]) / 2 }
  let r = 30
  for (const n of pts) r = Math.max(r, Math.hypot(n.x - c.x, n.y - c.y, inst.dims === 2 ? 0 : (n.z || 0) - c.z))
  const half = (cam.fov * Math.PI) / 360
  const halfW = Math.atan(Math.tan(half) * (cam.aspect || 1))
  const dist = (r / Math.sin(Math.min(half, halfW))) * 1.05
  inst.fitted = true
  if (inst.dims === 2) {
    g.cameraPosition({ x: c.x, y: c.y, z: dist }, c, ms)
  } else {
    const p = cam.position
    let dx = p.x - c.x, dy = p.y - c.y, dz = p.z - c.z
    if (Math.hypot(dx, dy, dz) < 1) { dx = 0; dy = 0; dz = 1 }      // camera sits at the center: look from the front
    const len = Math.hypot(dx, dy, dz)
    g.cameraPosition({ x: c.x + (dx / len) * dist, y: c.y + (dy / len) * dist, z: c.z + (dz / len) * dist }, c, ms)
  }
}

// The overview: the whole cloud, seen from outside. Saved once the layout settles, so
// closing a node always comes back to the same view.
function homeView(inst) {
  const pts = (inst.nodes || []).filter(n => Number.isFinite(n.x))
  const cam = inst.graph.camera()
  if (!pts.length || !cam) return null
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity]
  for (const n of pts) [n.x, n.y, n.z || 0].forEach((v, k) => { lo[k] = Math.min(lo[k], v); hi[k] = Math.max(hi[k], v) })
  const c = { x: (lo[0] + hi[0]) / 2, y: (lo[1] + hi[1]) / 2, z: inst.dims === 2 ? 0 : (lo[2] + hi[2]) / 2 }
  let r = 30
  for (const n of pts) r = Math.max(r, Math.hypot(n.x - c.x, n.y - c.y, inst.dims === 2 ? 0 : (n.z || 0) - c.z))
  const half = (cam.fov * Math.PI) / 360
  const halfW = Math.atan(Math.tan(half) * (cam.aspect || 1))
  const dist = (r / Math.sin(Math.min(half, halfW))) * 1.05
  return { pos: { x: c.x, y: c.y, z: c.z + dist }, lookAt: c }
}

function goHome(inst, ms = 1000) {
  stopTour(inst)
  if (!inst.home) inst.home = homeView(inst)
  if (!inst.home) return
  inst.fitted = true
  setAutoRotate(inst, false); clearTimeout(inst.idle)
  inst.graph.cameraPosition(inst.home.pos, inst.home.lookAt, ms)
  inst.idle = setTimeout(() => setAutoRotate(inst, true), ms + 100)   // then the slow spin again
}

// Close the open node: back to the overview, nothing dimmed.
function deselect(inst, tellPython) {
  if (!inst.selected) return
  inst.selected = null
  restyle(inst)
  goHome(inst)
  if (tellPython) inst.send("clicked", "")
}

// ---- hover label: drawn here, never sent to Python -----------------------------------
function placeHover(inst) {
  const el = inst.hoverEl
  if (!el) return
  if (!inst.hover || inst.px == null) { el.style.display = "none"; return }
  if (el.textContent !== inst.hover.label) el.textContent = inst.hover.label
  el.style.display = "block"
  const w = inst.wrap.clientWidth, h = inst.wrap.clientHeight
  let x = inst.px + 12, y = inst.py + 14
  if (x + el.offsetWidth > w - 4) x = Math.max(4, inst.px - el.offsetWidth - 12)
  if (y + el.offsetHeight > h - 4) y = Math.max(4, inst.py - el.offsetHeight - 10)
  el.style.transform = `translate(${x}px, ${y}px)`
}

function stopTour(inst) { inst.tour.forEach(clearTimeout); inst.tour = [] }

function tour(inst, ids) {                 // fly through each node, then show them all
  stopTour(inst)
  const nodes = ids.map(id => inst.byId.get(id)).filter(Boolean)
  nodes.forEach((n, k) => inst.tour.push(setTimeout(() => flyTo(inst, n, 1300), k * 2300)))
  if (nodes.length > 1) {
    inst.tour.push(setTimeout(() => fit(inst, ids, 1200), nodes.length * 2300))
  }
  inst.fitted = true
}

function setAutoRotate(inst, on) {
  const c = inst.graph.controls()
  c.autoRotate = on && inst.dims === 3
  c.autoRotateSpeed = 0.35
}

// ---- labels: none by default; nearby nodes when you zoom in close ---------------
function updateLabels(inst, THREE) {
  const g = inst.graph, cam = g.camera()
  if (!cam || !inst.layer || !inst.nodes) return
  const fwd = new THREE.Vector3(); cam.getWorldDirection(fwd)
  const p = cam.position, limit = LABEL_DIST[inst.dims]
  const near = []
  for (const n of inst.nodes) {
    if (!Number.isFinite(n.x) || inst.faded.has(n.id)) continue
    const dx = n.x - p.x, dy = n.y - p.y, dz = (n.z || 0) - p.z
    if (dx * fwd.x + dy * fwd.y + dz * fwd.z <= 0) continue       // behind the camera
    const d = Math.hypot(dx, dy, dz)
    const always = n.id === inst.selected || inst.marked.has(n.id)
    if (always || d < limit) near.push([always ? -1 : d, n, always])
  }
  near.sort((a, b) => a[0] - b[0])
  const w = inst.root.clientWidth, h = inst.root.clientHeight
  let k = 0
  for (const [, n, strong] of near.slice(0, MAX_LABELS)) {
    const s = g.graph2ScreenCoords(n.x, n.y, n.z || 0)
    if (s.x < 0 || s.y < 0 || s.x > w || s.y > h) continue
    let el = inst.layer.children[k]
    if (!el) { el = document.createElement("span"); inst.layer.appendChild(el) }
    if (el.textContent !== n.label) el.textContent = n.label
    el.className = strong ? "strong" : ""
    el.style.left = `${s.x}px`; el.style.top = `${s.y}px`; el.style.display = ""
    k++
  }
  for (; k < inst.layer.children.length; k++) inst.layer.children[k].style.display = "none"
}

// ---- data ----------------------------------------------------------------------
function setStructure(inst, d) {
  const old = new Map((inst.nodes || []).map(n => [n.id, n]))
  const nodes = d.nodes.map(([id, kind, label]) => Object.assign(old.get(id) || {}, { id, kind, label }))
  const nbrs = new Map(nodes.map(n => [n.id, []]))
  const links = d.links.map(([a, b]) => {
    nbrs.get(nodes[a].id).push(nodes[b].id); nbrs.get(nodes[b].id).push(nodes[a].id)
    return { source: nodes[a].id, target: nodes[b].id }
  })
  nodes.forEach(n => { if (n.val == null) n.val = 1 })
  inst.nodes = nodes
  inst.byId = new Map(nodes.map(n => [n.id, n]))
  inst.nbrs = nbrs
  inst.sizeKey = null                      // re-apply sizes to the new nodes
  inst.graph.graphData({ nodes, links })
  inst.fitted = false
  inst.home = null; inst.homeSettled = false
}

function setStyle(inst, d) {
  inst.nodes.forEach((n, k) => { n.color = d.colors[k] || "__TEXT_MUTED__" })
  // Size = the dot's radius (1 = normal); the library sizes by volume, so cube it.
  const sizes = d.sizes || [], key = sizes.join(",")
  if (key !== inst.sizeKey) {
    inst.sizeKey = key
    inst.nodes.forEach((n, k) => { n.val = Math.pow(sizes[k] || 1, 3) })
    inst.sizesChanged = true
  }
  inst.faded = new Set((d.faded || []).map(k => inst.nodes[k] && inst.nodes[k].id))
  inst.marked = new Set(d.marked || [])
  inst.selected = d.selected || null
}

function setDims(inst, dims) {
  inst.dims = dims
  const g = inst.graph
  g.numDimensions(dims)
  g.controls().enableRotate = dims === 3
  setAutoRotate(inst, dims === 3)
  if (dims === 2) g.cameraPosition({ x: 0, y: 0, z: 400 }, { x: 0, y: 0, z: 0 }, 800)
  inst.fitted = false
  inst.home = null; inst.homeSettled = false
}

// ---- setup (once per mounted component) --------------------------------------------
function setup(inst, mods) {
  const ForceGraph3D = mods.graph.default, THREE = mods.three
  const g = new ForceGraph3D(inst.root, { controlType: "orbit" })
  inst.graph = g
  g.backgroundColor(BG)
    .showNavInfo(false)
    .width(inst.root.clientWidth || 600)
    .height(inst.height)
    .nodeId("id")
    .nodeRelSize(2.2)
    .nodeVal("val")
    .nodeResolution(touch ? 6 : 10)
    .nodeOpacity(0.95)
    .nodeLabel(() => "")                                   // no library tooltip: see placeHover
    .onNodeHover(n => { inst.hover = n || null; placeHover(inst) })
    .nodeColor(n => nodeColor(inst, n))
    .linkColor(l => linkColor(inst, l))
    .linkOpacity(0.2)
    .linkWidth(0)
    .enableNodeDrag(!touch)
    .d3AlphaDecay(0.02)
    .d3VelocityDecay(0.3)
    .warmupTicks(40)
    .cooldownTime(15000)
    .onNodeClick(n => {
      stopTour(inst); setAutoRotate(inst, false)
      inst.selected = n.id
      restyle(inst)
      flyTo(inst, n)
      inst.send("clicked", n.id)
    })
    .onBackgroundClick(() => deselect(inst, true))        // empty space: back to the overview
    .onEngineStop(() => {
      // The layout has settled: remember the overview (once), and show it unless you
      // already went somewhere.
      if (!inst.homeSettled) { inst.home = homeView(inst); inst.homeSettled = true }
      if (!inst.fitted) goHome(inst, 900)
    })
  g.d3Force("charge").strength(-22)
  g.d3Force("link").distance(18)
  if (mods.forces) {   // like Obsidian: everything is gently pulled to the middle, so loners don't drift off
    for (const axis of ["x", "y", "z"]) g.d3Force(axis, mods.forces[`force${axis.toUpperCase()}`](0).strength(0.05))
  }
  g.renderer().setPixelRatio(Math.min(window.devicePixelRatio || 1, touch ? 1.5 : 2))

  // Soft glow, so warm nodes glow a little (skipped on phones to save battery).
  if (mods.bloom && mods.output && !touch) {
    // strength, radius, threshold: only bright colors (hot/warm people) pass the threshold
    g.scene().background = new THREE.Color(BG)   // the glow pass ignores the clear color
    const bloom = new mods.bloom.UnrealBloomPass(new THREE.Vector2(256, 256), __GLOW__, 0.3, 0.55)
    g.postProcessingComposer().addPass(bloom)
    g.postProcessingComposer().addPass(new mods.output.OutputPass())
  }

  // Slow auto-rotate when idle; stops the moment you touch it, resumes after 20s.
  const c = g.controls()
  c.addEventListener("start", () => { stopTour(inst); setAutoRotate(inst, false); clearTimeout(inst.idle) })
  c.addEventListener("end", () => {
    clearTimeout(inst.idle)
    inst.idle = setTimeout(() => setAutoRotate(inst, true), 20000)
  })

  // Hover label follows the pointer (absolute overlay, so it can't move anything).
  inst.wrap.addEventListener("pointermove", e => {
    const r = inst.wrap.getBoundingClientRect()
    inst.px = e.clientX - r.left; inst.py = e.clientY - r.top
    placeHover(inst)
  }, { passive: true })
  inst.wrap.addEventListener("pointerleave", () => { inst.hover = null; placeHover(inst) })
  inst.onKey = e => { if (e.key === "Escape") deselect(inst, true) }
  window.addEventListener("keydown", inst.onKey)

  // Streamlit briefly re-lays out the columns on every rerun (a ~20 ms blip), so only
  // react once the width has stayed put. A real change re-frames the overview.
  inst.resize = new ResizeObserver(() => {
    clearTimeout(inst.resizeT)
    inst.resizeT = setTimeout(() => {
      const w = inst.root.clientWidth
      if (w && w !== g.width()) { g.width(w); inst.home = null }
    }, 150)
  })
  inst.resize.observe(inst.root)
  inst.labelTimer = setInterval(() => updateLabels(inst, THREE), 120)
}

function update(inst) {
  const d = inst.data, g = inst.graph
  if (inst.height !== d.height) { inst.height = d.height; g.height(d.height) }
  if (d.version !== inst.version) {
    setStructure(inst, d); inst.version = d.version
    // Frame the cloud right away (the layout keeps settling for a few seconds, then the
    // final overview is saved), so the first view isn't cut off.
    setTimeout(() => {
      const v = !inst.fitted && homeView(inst)
      if (v) g.cameraPosition(v.pos, v.lookAt, 600)
    }, 400)
  }
  const wasOpen = inst.selected
  setStyle(inst, d)
  if (d.dims !== inst.dims) setDims(inst, d.dims)
  restyle(inst)
  if (wasOpen && !inst.selected) goHome(inst)            // closed with the panel's Close button
  if (d.fly && d.fly.token !== inst.flyToken) {   // search / reach out / "Show": fly there
    inst.flyToken = d.fly.token
    setAutoRotate(inst, false)
    const go = () => (d.fly.ids.length > 1 ? tour(inst, d.fly.ids) : flyTo(inst, inst.byId.get(d.fly.ids[0])))
    setTimeout(go, inst.nodes.some(n => Number.isFinite(n.x)) ? 50 : 2500)
  }
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const root = parentElement.querySelector(".brain-root")
  if (!root) return
  let inst = instances.get(parentElement)
  if (!inst) {
    inst = { root, layer: parentElement.querySelector(".brain-labels"), height: data.height,
             wrap: parentElement.querySelector(".brain-wrap"), hoverEl: parentElement.querySelector(".brain-hover"),
             hover: null, px: null, py: null, home: null, homeSettled: false,
             faded: new Set(), marked: new Set(), nbrs: new Map(), byId: new Map(), tour: [],
             selected: null, lit: null, version: null, dims: null }
    instances.set(parentElement, inst)
    const msg = parentElement.querySelector(".brain-msg")
    const optional = url => import(url).catch(() => null)   // no glow is fine
    inst.ready = Promise.all([import(LIBS.graph), import(LIBS.three), optional(LIBS.bloom),
                              optional(LIBS.output), optional(LIBS.forces)])
      .then(([graph, three, bloom, output, forces]) => {
        setup(inst, { graph, three, bloom, output, forces })
        if (msg) msg.remove()
      })
      .catch(err => { if (msg) msg.textContent = `Couldn't load the 3D graph (${err.message}). Check your connection.` })
  }
  parentElement.querySelector(".brain-wrap").style.height = `${data.height}px`
  inst.data = data
  inst.send = setTriggerValue
  inst.ready.then(() => { if (inst.graph) update(inst) })
  return () => {
    stopTour(inst)
    clearInterval(inst.labelTimer); clearTimeout(inst.idle); clearTimeout(inst.resizeT)
    if (inst.onKey) window.removeEventListener("keydown", inst.onKey)
    if (inst.resize) inst.resize.disconnect()
    if (inst.graph && inst.graph._destructor) inst.graph._destructor()
    instances.delete(parentElement)
  }
}
"""

# Colors, fonts and glow come from design.py (filled into the CSS and JS below).
TOKENS = {
    "__BG__": design.GRAPH_BG, "__BORDER__": design.BORDER, "__BORDER_STRONG__": design.BORDER_STRONG,
    "__SURFACE_RAISED__": design.SURFACE_RAISED, "__TEXT__": design.TEXT,
    "__TEXT_SECONDARY__": design.TEXT_SECONDARY, "__TEXT_MUTED__": design.TEXT_MUTED,
    "__CONNECTION__": design.CONNECTION, "__LINK_HIGHLIGHT__": design.GRAPH_LINK_HIGHLIGHT,
    "__GLOW__": str(design.GRAPH_GLOW), "__FONT__": design.FONT_STACK,
    "__RADIUS_CARD__": f"{design.RADIUS['card']}px", "__RADIUS_SM__": f"{design.RADIUS['sm']}px",
}


def _fill(text):
    for key, value in TOKENS.items():
        text = text.replace(key, value)
    return text


_GRAPH = st.components.v2.component(
    "second_brain_graph_3d", html=HTML, css=_fill(CSS),
    js=_fill(JS.replace("__LIBS__", "{" + ", ".join(f'{k}: "{v}"' for k, v in LIBS.items()) + "}")),
)


def brain_graph(structure, style, *, key, height=560, dims=3, selected=None, marked=(),
                fly=None, on_click=None):
    """Draw the graph. Returns the mount result; `.clicked` is the tapped node id
    ("" for the background) on the rerun right after a tap, else None.

    structure / style: brain.build_structure() and brain.style() output.
    dims: 3 or 2.  selected: node id whose neighbors light up.
    marked: node ids kept bright and labeled (search matches, people to reach out to).
    fly: {"token": any, "ids": [...]}: when the token changes, the camera flies to the
         node (or tours several).
    """
    return _GRAPH(
        key=key,
        data={"nodes": structure["nodes"], "links": structure["links"], "version": structure["version"],
              "colors": style["colors"], "sizes": style.get("sizes") or [], "faded": style["faded"], "dims": dims, "selected": selected,
              "marked": list(marked), "fly": fly, "height": height},
        height=height,
        on_clicked_change=on_click or (lambda: None),
    )
