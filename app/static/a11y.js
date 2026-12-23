// Accessibility helpers. Progressive enhancement: everything works without
// this script; it makes changes audible and keeps keyboard focus in place
// across the full page reload that follows each form submit.
(function () {
  "use strict";
  var KEY = "zinduka-refocus";

  // 1. Remember where focus should go after the reload.
  //    data-refocus="sel1, sel2": the first selector that matches gets focus.
  //    data-refocus-after-delete: the next item's tick button (or the one
  //    before it, or the "add item" box when the list becomes empty).
  document.addEventListener("submit", function (e) {
    var form = e.target, target = form.getAttribute("data-refocus");
    if (form.hasAttribute("data-refocus-after-delete")) {
      var li = form.closest("li");
      var next = li && (li.nextElementSibling || li.previousElementSibling);
      target = (next ? "#" + next.id + " .check, " : "") + "#text";
    }
    if (target) {
      try { sessionStorage.setItem(KEY, JSON.stringify({ path: location.pathname, target: target })); } catch (err) { /* private mode */ }
    }
  });

  function restoreFocus() {
    var saved = null;
    try { saved = JSON.parse(sessionStorage.getItem(KEY)); sessionStorage.removeItem(KEY); } catch (err) { /* ignore */ }
    // A form error wins: put the user on the first field that needs fixing.
    var invalid = document.querySelector('[aria-invalid="true"]');
    if (invalid) { invalid.focus(); return; }
    if (!saved || saved.path !== location.pathname) return;
    var parts = saved.target.split(",");
    for (var i = 0; i < parts.length; i++) {
      var el = null;
      try { el = document.querySelector(parts[i]); } catch (err) { /* bad selector */ }
      if (el && !el.disabled) { el.focus(); return; }
    }
  }

  // 2. Read out what just happened. A live region that is already filled when
  //    the page loads is usually not announced, so empty it and refill it.
  function announce() {
    var region = document.getElementById("announcer");
    if (!region) return;
    var texts = [];
    Array.prototype.forEach.call(region.querySelectorAll("p"), function (p) { texts.push(p.textContent); });
    Array.prototype.forEach.call(document.querySelectorAll("[data-announce]"), function (el) { texts.push(el.textContent.trim()); });
    if (!texts.length) return;
    region.textContent = "";
    setTimeout(function () { region.textContent = texts.join(" "); }, 400);
  }

  function onReady() {
    // After "load" plus a tick: a jump to #item-N happens on load and would
    // clear focus set any earlier.
    setTimeout(function () { restoreFocus(); announce(); }, 0);
  }
  if (document.readyState === "complete") onReady();
  else window.addEventListener("load", onReady);
})();
