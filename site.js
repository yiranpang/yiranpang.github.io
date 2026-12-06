// Small progressive enhancements. Every page reads fine without this file.
(function () {
  "use strict";

  // Light / dark theme. The initial value is set inline in <head> to avoid a flash.
  var root = document.documentElement;
  var toggle = document.querySelector(".theme-toggle");
  if (toggle) {
    toggle.addEventListener("click", function () {
      var next = root.dataset.theme === "dark" ? "light" : "dark";
      root.dataset.theme = next;
      try {
        localStorage.setItem("theme", next);
      } catch (e) {}
    });
  }

  // Abstract / BibTeX panels and Copy buttons.
  document.addEventListener("click", function (event) {
    var opener = event.target.closest("[data-toggle]");
    if (opener) {
      var panel = document.getElementById(opener.dataset.toggle);
      var open = panel.hidden;
      panel.hidden = !open;
      opener.setAttribute("aria-expanded", String(open));
      return;
    }
    var copy = event.target.closest("[data-copy]");
    if (copy && navigator.clipboard) {
      var code = document.getElementById(copy.dataset.copy).querySelector("pre");
      navigator.clipboard.writeText(code.textContent).then(function () {
        copy.textContent = "Copied";
        setTimeout(function () {
          copy.textContent = "Copy";
        }, 1500);
      });
    }
  });

  // Publication search and topic filter.
  var filter = document.querySelector(".pub-filter");
  if (!filter) return;
  filter.hidden = false;
  var search = document.getElementById("pub-search");
  var topicButtons = filter.querySelectorAll("[data-topic]");
  var groups = document.querySelectorAll(".year-group");
  var empty = document.querySelector(".pub-empty");
  var topic = "";

  function apply() {
    var terms = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    var shown = 0;
    groups.forEach(function (group) {
      var visible = 0;
      group.querySelectorAll(".pub").forEach(function (pub) {
        var match =
          (!topic || pub.dataset.topic === topic) &&
          terms.every(function (term) {
            return pub.dataset.search.indexOf(term) !== -1;
          });
        pub.hidden = !match;
        if (match) visible += 1;
      });
      group.hidden = visible === 0;
      shown += visible;
    });
    empty.hidden = shown !== 0;
  }

  search.addEventListener("input", apply);
  topicButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      topic = button.dataset.topic;
      topicButtons.forEach(function (other) {
        other.setAttribute("aria-pressed", String(other === button));
      });
      apply();
    });
  });
})();
