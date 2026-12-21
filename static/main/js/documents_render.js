document.addEventListener("DOMContentLoaded", () => {
    const rawEl = document.getElementById("documents-raw-content");
    const targetEl = document.getElementById("documents-rendered-content");

    if (!rawEl || !targetEl || typeof marked === "undefined") {
        return;
    }

    targetEl.innerHTML = marked.parse(rawEl.value);
});
