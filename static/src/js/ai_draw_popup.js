// Before generating a cover/card image with AI, offer the free
// alternative first: draw it yourself (the Fabric.js editor sits
// above the upload zone) and free drawing lessons. The user can
// always continue with AI; the popup can be switched off.
//
// Impact figures shown here are only what we actually measure:
// credits charged and, for Cloudflare images, the measured
// ~52 neurons/image. No kWh/CO2 figure is invented.
(function () {
    "use strict";

    var STORAGE_KEY = "rg_ai_draw_popup_off";
    // Defaults match Settings -> Card Decks AI -> Drawing
    // Lessons Popup; the live config is fetched from
    // /ai/drawing-lessons and replaces these.
    var config = {
        enabled: true,
        lessons: [
            {name: "Drawabox", url: "https://drawabox.com/"},
            {name: "Ctrl+Paint",
             url: "https://www.ctrlpaint.com/"}
        ]
    };
    var IMAGE_FORM = /\/ai\/generate\/(cover|card-image|all-images)\//;

    function langEn() {
        return (document.documentElement.lang || "")
            .toLowerCase().indexOf("en") === 0;
    }
    function msg(pt, en) { return langEn() ? en : pt; }

    function isImageGeneration(form) {
        var action = form.getAttribute("action") || "";
        if (IMAGE_FORM.test(action)) { return true; }
        // Whole-deck generation only when images are included.
        if (/\/ai\/generate\/deck$/.test(action)) {
            var box = form.querySelector(
                'input[name="with_images"]');
            return !!(box && box.checked);
        }
        return false;
    }

    function escapeHtml(text) {
        return String(text).replace(/[&<>"']/g, function (c) {
            return {"&": "&amp;", "<": "&lt;", ">": "&gt;",
                    '"': "&quot;", "'": "&#39;"}[c];
        });
    }

    function lessonsHtml() {
        var descriptions = {
            "Drawabox": msg(
                "curso gratuito de fundamentos, por exercícios",
                "free fundamentals course, exercise-based"),
            "Ctrl+Paint": msg(
                "vídeos curtos gratuitos de desenho/pintura digital",
                "free short digital drawing/painting videos")
        };
        return config.lessons.map(function (lesson) {
            var desc = descriptions[lesson.name];
            return '<li><a href="' + escapeHtml(lesson.url)
                + '" target="_blank" rel="noopener noreferrer">'
                + escapeHtml(lesson.name) + "</a>"
                + (desc ? " — " + desc : "") + "</li>";
        }).join("");
    }

    function close(overlay) {
        overlay.remove();
        document.removeEventListener("keydown", overlay._esc);
    }

    function showPopup(form) {
        var overlay = document.createElement("div");
        overlay.className = "rg-ai-popup-overlay";
        overlay.setAttribute("role", "dialog");
        overlay.setAttribute("aria-modal", "true");
        overlay.innerHTML =
            '<div class="rg-ai-popup card shadow">'
            + '<div class="card-body">'
            + "<h2 class=\"h5\">✏️ "
            + msg("E se desenhasses tu?",
                  "What if you drew it yourself?")
            + "</h2>"
            + "<p>"
            + msg("Gerar imagens com IA consome créditos e recursos "
                  + "de computação (cerca de 52 neurons por imagem "
                  + "no nosso fornecedor). Desenhar é grátis — e "
                  + "há um editor de desenho logo acima da zona de "
                  + "upload da capa/carta.",
                  "Generating images with AI uses credits and "
                  + "computing resources (about 52 neurons per "
                  + "image with our provider). Drawing is free — "
                  + "and there is a drawing editor right above "
                  + "the cover/card upload zone.")
            + "</p>"
            + "<p class=\"mb-1\"><strong>"
            + msg("Aulas de desenho grátis:",
                  "Free drawing lessons:")
            + "</strong></p>"
            + "<ul>" + lessonsHtml() + "</ul>"
            + '<div class="d-flex flex-wrap gap-2 mt-3">'
            + '<button type="button" class="btn btn-primary btn-sm '
            + 'rg-ai-popup-draw">'
            + msg("Desenhar eu mesmo", "Draw it myself")
            + "</button>"
            + '<button type="button" class="btn btn-outline-primary '
            + 'btn-sm rg-ai-popup-generate">'
            + msg("Gerar com IA mesmo assim",
                  "Generate with AI anyway")
            + "</button>"
            + '<button type="button" class="btn btn-link btn-sm '
            + 'rg-ai-popup-cancel">'
            + msg("Cancelar", "Cancel")
            + "</button></div>"
            + '<label class="form-check mt-3">'
            + '<input type="checkbox" class="form-check-input '
            + 'rg-ai-popup-off"/> '
            + '<span class="form-check-label">'
            + msg("Não mostrar outra vez", "Don't show again")
            + "</span></label>"
            + "</div></div>";
        document.body.appendChild(overlay);

        overlay._esc = function (ev) {
            if (ev.key === "Escape") { close(overlay); }
        };
        document.addEventListener("keydown", overlay._esc);
        overlay.addEventListener("click", function (ev) {
            if (ev.target === overlay) { close(overlay); }
        });

        function rememberChoice() {
            if (overlay.querySelector(".rg-ai-popup-off").checked) {
                try {
                    localStorage.setItem(STORAGE_KEY, "1");
                } catch (e) {}
            }
        }

        overlay.querySelector(".rg-ai-popup-cancel")
            .addEventListener("click", function () {
                rememberChoice();
                close(overlay);
            });
        overlay.querySelector(".rg-ai-popup-draw")
            .addEventListener("click", function () {
                rememberChoice();
                close(overlay);
                var toggle = document.querySelector(
                    ".rg-draw-toggle");
                if (toggle) {
                    toggle.scrollIntoView(
                        {behavior: "smooth", block: "center"});
                    var panel = toggle.parentElement.querySelector(
                        ".rg-draw-panel");
                    if (panel && panel.hidden) { toggle.click(); }
                }
            });
        overlay.querySelector(".rg-ai-popup-generate")
            .addEventListener("click", function () {
                rememberChoice();
                close(overlay);
                form.dataset.rgAiPopupOk = "1";
                form.requestSubmit
                    ? form.requestSubmit() : form.submit();
            });
        var first = overlay.querySelector(".rg-ai-popup-draw");
        if (first) { first.focus(); }
    }

    function init() {
        fetch("/ai/drawing-lessons",
              {credentials: "same-origin"})
            .then(function (resp) {
                return resp.ok ? resp.json() : null;
            })
            .then(function (data) {
                if (data && Array.isArray(data.lessons)) {
                    config = data;
                }
            })
            .catch(function () {});
        document.querySelectorAll("form").forEach(function (form) {
            if (!isImageGeneration(form)
                    || form.dataset.rgAiPopupBound) {
                return;
            }
            form.dataset.rgAiPopupBound = "1";
            form.addEventListener("submit", function (ev) {
                if (form.dataset.rgAiPopupOk
                        || !config.enabled) { return; }
                try {
                    if (localStorage.getItem(STORAGE_KEY)) {
                        return;
                    }
                } catch (e) {}
                ev.preventDefault();
                showPopup(form);
            });
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init);
    } else {
        init();
    }
})();
