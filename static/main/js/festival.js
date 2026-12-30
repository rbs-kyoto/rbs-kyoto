(() => {
    const initVenueSwitch = () => {
        const buttons = [...document.querySelectorAll("[data-festival-venue-button]")];
        const panels = [...document.querySelectorAll("[data-festival-venue-panel]")];
        if (buttons.length < 2 || panels.length < 2) return;
        // 切替で位置がずれないよう、パネルを重ねて高さを揃える表示に変える
        panels[0].closest(".festival-venue-panels")?.classList.add("is-switching");
        const select = (venueId, focus = false) => {
            buttons.forEach((button) => {
                const selected = button.dataset.festivalVenueButton === venueId;
                button.setAttribute("aria-selected", String(selected));
                button.tabIndex = selected ? 0 : -1;
                if (selected && focus) button.focus();
            });
            panels.forEach((panel) => {
                panel.hidden = panel.dataset.festivalVenuePanel !== venueId;
            });
        };
        buttons.forEach((button, index) => {
            button.addEventListener("click", () => select(button.dataset.festivalVenueButton));
            button.addEventListener("keydown", (event) => {
                if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
                event.preventDefault();
                const step = event.key === "ArrowRight" ? 1 : -1;
                const next = buttons[(index + step + buttons.length) % buttons.length];
                select(next.dataset.festivalVenueButton, true);
            });
        });
        select(buttons[0].dataset.festivalVenueButton);
    };

    const initReveal = () => {
        const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
        if (reducedMotion.matches || !("IntersectionObserver" in window)) return;
        document.documentElement.classList.add("festival-js");
        const targets = document.querySelectorAll(".festival-reveal:not(.is-visible)");
        if (!targets.length) return;
        const observer = new IntersectionObserver((entries) => {
            entries.forEach((entry) => {
                if (entry.isIntersecting) {
                    entry.target.classList.add("is-visible");
                    observer.unobserve(entry.target);
                }
            });
        }, { rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
        targets.forEach((target) => observer.observe(target));
    };

    const init = () => { initVenueSwitch(); initReveal(); };
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init, { once: true });
    } else {
        init();
    }
})();
