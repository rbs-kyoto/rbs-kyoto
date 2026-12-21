// Documents 編集画面: リッチテキスト一画面で Markdown 記法も効く。
// 保存時は本文を構造化データ（ProseMirror 互換 JSON）にして送る。
(function () {
    "use strict";

    const form = document.getElementById("documents-form");
    const editor = document.getElementById("documents-editor");
    if (!form || !editor) return;
    const hidden = document.getElementById("documents-content-json");
    const status = document.getElementById("documents-editor-status");
    const imageInput = document.getElementById("documents-editor-image-input");
    const documentId = editor.closest(".documents-editor")?.dataset.documentId || "";

    if (!editor.innerHTML.trim()) {
        editor.innerHTML = "<p><br></p>";
    }
    document.execCommand("defaultParagraphSeparator", false, "p");

    function setStatus(message) {
        if (status) status.textContent = message || "";
    }

    // --- DOM -> 構造化データ ---------------------------------------------

    function inlineNodes(node, marks) {
        const result = [];
        node.childNodes.forEach((child) => {
            if (child.nodeType === Node.TEXT_NODE) {
                const text = child.textContent.replace(/\u200B/g, "");
                if (text) {
                    const textNode = { type: "text", text };
                    if (marks.length) textNode.marks = marks.map((m) => ({ ...m }));
                    result.push(textNode);
                }
                return;
            }
            if (child.nodeType !== Node.ELEMENT_NODE) return;
            const tag = child.tagName.toLowerCase();
            if (tag === "br") {
                result.push({ type: "hardBreak" });
            } else if (tag === "img") {
                result.push({
                    type: "image",
                    attrs: { src: child.getAttribute("src") || "", alt: child.getAttribute("alt") || "" },
                });
            } else if (tag === "strong" || tag === "b") {
                result.push(...inlineNodes(child, [...marks, { type: "bold" }]));
            } else if (tag === "em" || tag === "i") {
                result.push(...inlineNodes(child, [...marks, { type: "italic" }]));
            } else if (tag === "s" || tag === "del" || tag === "strike") {
                result.push(...inlineNodes(child, [...marks, { type: "strike" }]));
            } else if (tag === "code") {
                result.push(...inlineNodes(child, [{ type: "code" }]));
            } else if (tag === "a") {
                result.push(
                    ...inlineNodes(child, [
                        ...marks,
                        { type: "link", attrs: { href: child.getAttribute("href") || "" } },
                    ])
                );
            } else {
                result.push(...inlineNodes(child, marks));
            }
        });
        return result;
    }

    function blockNodes(node) {
        const result = [];
        node.childNodes.forEach((child) => {
            if (child.nodeType === Node.TEXT_NODE) {
                if (child.textContent.trim()) {
                    result.push({
                        type: "paragraph",
                        content: [{ type: "text", text: child.textContent }],
                    });
                }
                return;
            }
            if (child.nodeType !== Node.ELEMENT_NODE) return;
            const tag = child.tagName.toLowerCase();
            if (tag === "p" || tag === "div") {
                if (child.querySelector(":scope > table")) {
                    result.push(...blockNodes(child));
                    return;
                }
                const content = inlineNodes(child, []);
                const onlyImage =
                    content.length === 1 && content[0].type === "image";
                if (onlyImage) {
                    result.push(content[0]);
                } else {
                    const paragraph = { type: "paragraph" };
                    const cleaned = content.filter(
                        (n, i) =>
                            !(n.type === "hardBreak" && i === content.length - 1)
                    );
                    if (cleaned.length) paragraph.content = cleaned;
                    result.push(paragraph);
                }
            } else if (/^h[1-6]$/.test(tag)) {
                result.push({
                    type: "heading",
                    attrs: { level: Number(tag[1]) },
                    content: inlineNodes(child, []),
                });
            } else if (tag === "ul" || tag === "ol") {
                const list = {
                    type: tag === "ul" ? "bulletList" : "orderedList",
                    content: [],
                };
                if (tag === "ol") {
                    const start = Number(child.getAttribute("start") || 1);
                    if (start !== 1) list.attrs = { start };
                }
                child.querySelectorAll(":scope > li").forEach((li) => {
                    let blocks = blockNodes(li);
                    if (!blocks.length) {
                        blocks = [
                            { type: "paragraph", content: inlineNodes(li, []) },
                        ];
                    }
                    list.content.push({ type: "listItem", content: blocks });
                });
                result.push(list);
            } else if (tag === "blockquote") {
                let blocks = blockNodes(child);
                if (!blocks.length) {
                    blocks = [
                        { type: "paragraph", content: inlineNodes(child, []) },
                    ];
                }
                result.push({ type: "blockquote", content: blocks });
            } else if (tag === "pre") {
                result.push({
                    type: "codeBlock",
                    content: [{ type: "text", text: child.textContent.replace(/\n$/, "") }],
                });
            } else if (tag === "hr") {
                result.push({ type: "horizontalRule" });
            } else if (tag === "table") {
                const rows = [];
                child.querySelectorAll(":scope > tbody > tr, :scope > thead > tr, :scope > tr").forEach((tr) => {
                    const cells = [];
                    tr.querySelectorAll(":scope > th, :scope > td").forEach((cell) => {
                        let blocks = blockNodes(cell);
                        if (!blocks.length) {
                            blocks = [
                                { type: "paragraph", content: inlineNodes(cell, []) },
                            ];
                        }
                        cells.push({
                            type: cell.tagName.toLowerCase() === "th" ? "tableHeader" : "tableCell",
                            content: blocks,
                        });
                    });
                    if (cells.length) rows.push({ type: "tableRow", content: cells });
                });
                if (rows.length) result.push({ type: "table", content: rows });
            } else if (tag === "img") {
                result.push({
                    type: "image",
                    attrs: { src: child.getAttribute("src") || "", alt: child.getAttribute("alt") || "" },
                });
            } else {
                result.push(...blockNodes(child));
            }
        });
        return result;
    }

    function serialize() {
        let blocks = blockNodes(editor);
        if (!blocks.length) blocks = [{ type: "paragraph" }];
        return { type: "doc", content: blocks };
    }

    form.addEventListener("submit", () => {
        hidden.value = JSON.stringify(serialize());
    });

    // --- 書式コマンド ------------------------------------------------------

    function exec(command, value) {
        editor.focus();
        document.execCommand(command, false, value || null);
    }

    function wrapSelectionWithCode() {
        const selection = window.getSelection();
        if (!selection.rangeCount || selection.isCollapsed) return;
        const range = selection.getRangeAt(0);
        const code = document.createElement("code");
        try {
            range.surroundContents(code);
        } catch (error) {
            code.textContent = range.toString();
            range.deleteContents();
            range.insertNode(code);
        }
        selection.removeAllRanges();
        const after = document.createRange();
        after.setStartAfter(code);
        after.collapse(true);
        selection.addRange(after);
    }

    function insertTable() {
        const html =
            '<div class="documents-table-wrap"><table><tbody>' +
            "<tr><th>見出し</th><th>見出し</th><th>見出し</th></tr>" +
            "<tr><td><br></td><td><br></td><td><br></td></tr>" +
            "<tr><td><br></td><td><br></td><td><br></td></tr>" +
            "</tbody></table></div><p><br></p>";
        exec("insertHTML", html);
    }

    const commands = {
        h1: () => exec("formatBlock", "h1"),
        h2: () => exec("formatBlock", "h2"),
        h3: () => exec("formatBlock", "h3"),
        paragraph: () => exec("formatBlock", "p"),
        bold: () => exec("bold"),
        italic: () => exec("italic"),
        strike: () => exec("strikeThrough"),
        code: wrapSelectionWithCode,
        link: () => {
            const url = window.prompt("リンク先URL");
            if (url) exec("createLink", url);
        },
        bulletList: () => exec("insertUnorderedList"),
        orderedList: () => exec("insertOrderedList"),
        blockquote: () => exec("formatBlock", "blockquote"),
        codeBlock: () => exec("formatBlock", "pre"),
        horizontalRule: () => exec("insertHorizontalRule"),
        table: insertTable,
        image: () => imageInput.click(),
    };

    editor
        .closest(".documents-editor")
        .querySelectorAll("[data-command]")
        .forEach((button) => {
            button.addEventListener("mousedown", (event) => event.preventDefault());
            button.addEventListener("click", () => {
                const command = commands[button.dataset.command];
                if (command) command();
            });
        });

    // --- 画像アップロード・貼り付け ----------------------------------------

    async function uploadImage(file) {
        if (!file || !file.type.startsWith("image/")) return;
        setStatus("画像をアップロード中…");
        const formData = new FormData();
        formData.append("image", file);
        if (documentId) formData.append("document_id", documentId);
        const csrf = form.querySelector("[name=csrfmiddlewaretoken]").value;
        try {
            const response = await fetch("/documents/images/upload/", {
                method: "POST",
                headers: { "X-CSRFToken": csrf },
                body: formData,
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || "アップロードに失敗しました。");
            editor.focus();
            document.execCommand(
                "insertHTML",
                false,
                `<p><img src="${data.url}" alt=""></p><p><br></p>`
            );
            setStatus("");
        } catch (error) {
            setStatus(error.message);
        }
    }

    imageInput.addEventListener("change", () => {
        uploadImage(imageInput.files[0]);
        imageInput.value = "";
    });

    editor.addEventListener("paste", (event) => {
        const files = [...(event.clipboardData?.files || [])].filter((f) =>
            f.type.startsWith("image/")
        );
        if (files.length) {
            event.preventDefault();
            files.forEach(uploadImage);
            return;
        }
        const text = event.clipboardData?.getData("text/plain");
        if (text && !event.clipboardData.types.includes("text/html")) {
            event.preventDefault();
            document.execCommand("insertText", false, text);
        }
    });

    editor.addEventListener("dragover", (event) => event.preventDefault());
    editor.addEventListener("drop", (event) => {
        const files = [...(event.dataTransfer?.files || [])].filter((f) =>
            f.type.startsWith("image/")
        );
        if (files.length) {
            event.preventDefault();
            files.forEach(uploadImage);
        }
    });

    // --- Markdown 記法ショートカット ---------------------------------------

    function currentBlock() {
        const selection = window.getSelection();
        if (!selection.rangeCount) return null;
        let node = selection.getRangeAt(0).startContainer;
        if (node.nodeType === Node.TEXT_NODE) node = node.parentElement;
        while (node && node !== editor && !/^(P|H[1-6]|LI|BLOCKQUOTE|PRE|TD|TH)$/.test(node.tagName)) {
            node = node.parentElement;
        }
        return node === editor ? null : node;
    }

    function textBeforeCaret(block) {
        const selection = window.getSelection();
        const range = selection.getRangeAt(0).cloneRange();
        range.selectNodeContents(block);
        range.setEnd(selection.getRangeAt(0).startContainer, selection.getRangeAt(0).startOffset);
        return range.toString();
    }

    function deleteBeforeCaret(block, length) {
        const selection = window.getSelection();
        const range = selection.getRangeAt(0).cloneRange();
        range.selectNodeContents(block);
        range.setEnd(selection.getRangeAt(0).startContainer, selection.getRangeAt(0).startOffset);
        range.deleteContents();
        selection.removeAllRanges();
        const caret = document.createRange();
        caret.setStart(block, 0);
        caret.collapse(true);
        selection.addRange(caret);
    }

    const blockShortcuts = [
        [/^#$/, () => exec("formatBlock", "h1")],
        [/^##$/, () => exec("formatBlock", "h2")],
        [/^###$/, () => exec("formatBlock", "h3")],
        [/^[-*+]$/, () => exec("insertUnorderedList")],
        [/^\d+[.)]$/, () => exec("insertOrderedList")],
        [/^>$/, () => exec("formatBlock", "blockquote")],
        [/^```$/, () => exec("formatBlock", "pre")],
    ];

    editor.addEventListener("keydown", (event) => {
        if (event.key !== " " && event.key !== "Enter") return;
        const block = currentBlock();
        if (!block || block.tagName === "PRE" || block.tagName === "LI") return;
        const before = textBeforeCaret(block).trim();
        for (const [pattern, apply] of blockShortcuts) {
            if (pattern.test(before)) {
                if (event.key === "Enter" && before !== "```") return;
                event.preventDefault();
                deleteBeforeCaret(block, before.length);
                apply();
                return;
            }
        }
        if (event.key === "Enter" && /^(-{3,}|\*{3,})$/.test(before)) {
            event.preventDefault();
            deleteBeforeCaret(block, before.length);
            exec("insertHorizontalRule");
        }
    });

    // **太字** / *斜体* / ~~打ち消し~~ / `コード` を打ったその場で変換する。
    const inlinePattern = /(\*\*|~~|`|\*)([^*~`]+)\1$/;
    const inlineTags = { "**": "strong", "*": "em", "~~": "s", "`": "code" };

    editor.addEventListener("input", () => {
        const selection = window.getSelection();
        if (!selection.rangeCount || !selection.isCollapsed) return;
        const node = selection.getRangeAt(0).startContainer;
        if (node.nodeType !== Node.TEXT_NODE) return;
        if (node.parentElement.closest("pre, code")) return;
        const offset = selection.getRangeAt(0).startOffset;
        const before = node.textContent.slice(0, offset);
        const match = before.match(inlinePattern);
        if (!match) return;
        const [, marker, inner] = match;
        // **太字* の途中（閉じの1つ目）で斜体に誤変換しない。
        const charBefore = before[offset - match[0].length - 1];
        if (charBefore === marker[0]) return;

        const start = offset - match[0].length;
        const element = document.createElement(inlineTags[marker]);
        element.textContent = inner;
        const range = document.createRange();
        range.setStart(node, start);
        range.setEnd(node, offset);
        range.deleteContents();
        range.insertNode(element);
        // 変換直後の入力が書式の中に入らないよう、書式なしの位置を作る。
        const tail = document.createTextNode("\u200B");
        element.after(tail);
        selection.removeAllRanges();
        const caret = document.createRange();
        caret.setStartAfter(tail);
        caret.collapse(true);
        selection.addRange(caret);
    });
})();
