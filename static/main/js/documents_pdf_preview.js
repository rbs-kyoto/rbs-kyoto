// PDF.js で PDF のページだけを canvas に描画する（ビューワーのUIなし）。
// PDF.js 本体は static/main/vendor/pdfjs/ に同梱（pdfjs-dist 4.10.38、
// Apache License 2.0。ライセンス文は同フォルダの LICENSE）。
// 本番サーバーが .mjs を JavaScript として配信しないため、
// PDF.js 本体と Worker は .js の名前で同梱する。
import * as pdfjsLib from "../vendor/pdfjs/pdf.min.js";

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  "../vendor/pdfjs/pdf.worker.min.js",
  import.meta.url,
).href;

async function renderPreview(container) {
  const url = container.dataset.pdfUrl;
  if (!url) return;
  try {
    const pdf = await pdfjsLib.getDocument({ url }).promise;
    const width = container.clientWidth || 800;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    container.textContent = "";
    for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber += 1) {
      const page = await pdf.getPage(pageNumber);
      const baseViewport = page.getViewport({ scale: 1 });
      const scale = (width / baseViewport.width) * dpr;
      const viewport = page.getViewport({ scale });
      const canvas = document.createElement("canvas");
      canvas.className = "documents-pdf__page";
      canvas.width = Math.floor(viewport.width);
      canvas.height = Math.floor(viewport.height);
      container.appendChild(canvas);
      await page.render({ canvasContext: canvas.getContext("2d"), viewport })
        .promise;
    }
  } catch (error) {
    console.error("PDFプレビューの描画に失敗しました", error);
    container.classList.add("documents-pdf--error");
    const message = document.createElement("p");
    message.textContent = "PDFプレビューを表示できませんでした。";
    const link = document.createElement("a");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = "PDFを開く";
    message.appendChild(link);
    container.replaceChildren(message);
  }
}

document
  .querySelectorAll("[data-pdf-preview]")
  .forEach((container) => renderPreview(container));
