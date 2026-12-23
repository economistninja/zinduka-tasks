// Drag-and-drop reordering for a list's items (desktop mouse).
// Progressive enhancement: without this script the ↑ ↓ buttons still work,
// and they are the way to reorder by keyboard or on a phone.
(function () {
  "use strict";
  var list = document.querySelector("ul.items[data-reorderable]");
  var form = document.getElementById("reorder-form");
  if (!list || !form) return;

  var dragged = null;
  var startOrder = "";

  function items() { return Array.prototype.slice.call(list.querySelectorAll("li.item")); }
  function order() { return items().map(function (li) { return li.dataset.id; }).join(","); }

  items().forEach(function (li) {
    li.draggable = true;
    li.classList.add("draggable");
    li.addEventListener("dragstart", function (e) {
      // Don't start a drag from a button, link or field inside the row.
      if (e.target.closest && e.target.closest("button, a, input")) { e.preventDefault(); return; }
      dragged = li;
      startOrder = order();
      li.classList.add("dragging");
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", li.dataset.id);
    });
    li.addEventListener("dragend", function () {
      li.classList.remove("dragging");
      dragged = null;
      var now = order();
      if (now !== startOrder) {
        form.elements.order.value = now;
        form.submit();
      }
    });
  });

  list.addEventListener("dragover", function (e) {
    if (!dragged) return;
    e.preventDefault();
    var over = e.target.closest ? e.target.closest("li.item") : null;
    if (!over || over === dragged) return;
    // Open and done items stay in their own groups.
    if (over.classList.contains("done") !== dragged.classList.contains("done")) return;
    var box = over.getBoundingClientRect();
    var before = e.clientY < box.top + box.height / 2;
    list.insertBefore(dragged, before ? over : over.nextSibling);
  });
  list.addEventListener("drop", function (e) { e.preventDefault(); });

  // Focus after a ↑/↓ press is put back by a11y.js (data-refocus on the form).
})();
