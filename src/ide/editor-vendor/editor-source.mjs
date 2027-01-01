// NOL IDE editor adapter: real CodeMirror 6 (pinned, bundled locally, no CDN).
// Build: `npm run build` in this directory -> ../web/vendor/editor.bundle.js
import { basicSetup } from "codemirror";
import { EditorView, keymap } from "@codemirror/view";
import { EditorState, EditorSelection, Prec } from "@codemirror/state";
import { indentWithTab } from "@codemirror/commands";
import {
  search, SearchQuery, setSearchQuery, findNext, findPrevious,
  replaceNext, replaceAll, openSearchPanel, closeSearchPanel,
} from "@codemirror/search";
import { undo, redo, undoDepth, redoDepth } from "@codemirror/commands";
import { HighlightStyle, syntaxHighlighting, StreamLanguage } from "@codemirror/language";
import { tags as t } from "@lezer/highlight";
import { javascript } from "@codemirror/lang-javascript";
import { python } from "@codemirror/lang-python";
import { json } from "@codemirror/lang-json";
import { html } from "@codemirror/lang-html";
import { css } from "@codemirror/lang-css";
import { markdown } from "@codemirror/lang-markdown";

export const EDITOR_KIND = "codemirror6";

// Lexical highlighting only; authoritative syntax/type/address validation is the
// locked @R compiler exposed through the existing IDE diagnostics endpoint.
const nolReferenceLanguage=StreamLanguage.define({
  token(stream){
    if(stream.eatSpace())return null;
    if(stream.match(/^\/\/.*/))return "comment";
    if(stream.match(/^@R\b|^(?:node|in|emit)\b/))return "keyword";
    if(stream.match(/^#[0-9a-f]{64}\b/))return "string";
    if(stream.match(/^\$[A-Za-z][A-Za-z0-9_]*/))return "variableName";
    if(stream.match(/^(?:object|array|string|number|bool|sha256|epoch_ms)\b/))return "typeName";
    if(stream.match(/^[0-9]+(?:\.[0-9]+)*/))return "number";
    if(stream.match(/^[>=?:!@]/))return "operator";
    stream.next();return null;
  }
});
const LANGUAGES = {
  nol: ["NOL locked references", () => nolReferenceLanguage],
  js: ["JavaScript", () => javascript()],
  mjs: ["JavaScript", () => javascript()],
  cjs: ["JavaScript", () => javascript()],
  jsx: ["JavaScript (JSX)", () => javascript({ jsx: true })],
  ts: ["TypeScript", () => javascript({ typescript: true })],
  tsx: ["TypeScript (JSX)", () => javascript({ typescript: true, jsx: true })],
  py: ["Python", () => python()],
  pyi: ["Python", () => python()],
  json: ["JSON", () => json()],
  html: ["HTML", () => html()],
  htm: ["HTML", () => html()],
  css: ["CSS", () => css()],
  md: ["Markdown", () => markdown()],
  markdown: ["Markdown", () => markdown()],
};

function extOf(path) {
  const base = String(path || "").split(/[\\/]/).pop() || "";
  const i = base.lastIndexOf(".");
  return i > 0 || (i === 0 && base.length > 1) ? base.slice(i + 1).toLowerCase() : "";
}

export function languageNameFor(path) {
  const entry = LANGUAGES[extOf(path)];
  return entry ? entry[0] : "Plain text";
}

function languageExtensionFor(path) {
  const entry = LANGUAGES[extOf(path)];
  return entry ? [entry[1]()] : [];
}

// Highlight classes map to Carbon-token rules already present in shell.css.
const highlight = HighlightStyle.define([
  { tag: [t.keyword, t.controlKeyword, t.definitionKeyword, t.moduleKeyword, t.operatorKeyword, t.modifier, t.heading, t.tagName], class: "token-keyword" },
  { tag: [t.string, t.special(t.string), t.regexp, t.character, t.attributeValue], class: "token-string" },
  { tag: [t.comment, t.lineComment, t.blockComment, t.docComment], class: "token-comment" },
  { tag: [t.number, t.integer, t.float, t.bool, t.null, t.atom], class: "token-number" },
]);

// All colors/spacing come from Carbon tokens via CSS variables (no hex).
const theme = EditorView.theme({
  "&": {
    height: "100%",
    color: "var(--nol-shell-text-primary)",
    "-webkit-text-fill-color": "var(--nol-shell-text-primary)",
    backgroundColor: "var(--nol-shell-background)",
    fontSize: "var(--nol-typography-body)",
  },
  ".cm-scroller": { fontFamily: "var(--mono)", lineHeight: "var(--code-line)", overflow: "auto" },
  ".cm-content": { caretColor: "var(--nol-shell-text-primary)" },
  "&.cm-focused": { outline: "var(--nol-spacing-01) solid var(--nol-shell-link-primary)", outlineOffset: "calc(-1 * var(--nol-spacing-01))" },
  ".cm-cursor, .cm-dropCursor": { borderLeftColor: "var(--nol-shell-text-primary)" },
  "&.cm-focused > .cm-scroller > .cm-selectionLayer .cm-selectionBackground, .cm-selectionBackground, ::selection": {
    backgroundColor: "var(--nol-shell-layer-hover-01)",
  },
  ".cm-activeLine": { backgroundColor: "var(--nol-shell-layer-hover-01)" },
  ".cm-gutters": {
    backgroundColor: "var(--nol-shell-layer-01)",
    color: "var(--nol-shell-text-secondary)",
    border: "none",
    borderRight: "var(--nol-spacing-01) solid var(--nol-shell-border-subtle-01)",
  },
  ".cm-activeLineGutter": { backgroundColor: "var(--nol-shell-layer-hover-01)", color: "var(--nol-shell-text-primary)" },
  ".cm-selectionMatch": { backgroundColor: "var(--nol-shell-layer-hover-01)", outline: "var(--nol-spacing-01) solid var(--nol-shell-border-subtle-01)" },
  ".cm-searchMatch": { backgroundColor: "var(--nol-shell-layer-hover-01)", outline: "var(--nol-spacing-01) solid var(--nol-shell-link-primary)" },
  ".cm-searchMatch.cm-searchMatch-selected": { backgroundColor: "var(--nol-shell-layer-hover-01)" },
  ".cm-panels": {
    backgroundColor: "var(--nol-shell-layer-01)",
    color: "var(--nol-shell-text-primary)",
    borderColor: "var(--nol-shell-border-subtle-01)",
  },
  ".cm-panel.cm-search input, .cm-panel.cm-search button": {
    backgroundColor: "var(--nol-shell-background)",
    color: "var(--nol-shell-text-primary)",
    border: "var(--nol-spacing-01) solid var(--nol-shell-border-strong-01)",
    minHeight: "var(--touch)",
  },
  ".cm-matchingBracket, .cm-nonmatchingBracket": { outline: "var(--nol-spacing-01) solid var(--nol-shell-link-primary)", backgroundColor: "transparent" },
  ".cm-tooltip": {
    backgroundColor: "var(--nol-shell-layer-01)",
    color: "var(--nol-shell-text-primary)",
    border: "var(--nol-spacing-01) solid var(--nol-shell-border-strong-01)",
  },
}, { dark: true });

function readNonce(explicit) {
  if (explicit) return explicit;
  try {
    const meta = document.querySelector("meta[name=nol-csp-nonce]");
    return meta ? meta.content : "";
  } catch (_e) {
    return "";
  }
}

// Session restore: validate and clamp untrusted {anchor,head} ranges to the document.
const MAX_RESTORE_RANGES = 256;
function clampSelection(ranges, length) {
  if (!Array.isArray(ranges) || !ranges.length) return null;
  const clamp = (n) => Math.min(length, Math.max(0, Math.trunc(Number(n)) || 0));
  const out = ranges.slice(0, MAX_RESTORE_RANGES).map((r) => EditorSelection.range(clamp(r && r.anchor), clamp(r && r.head)));
  return EditorSelection.create(out, out.length - 1);
}

export class NolEditor {
  /**
   * @param {HTMLElement} host element CodeMirror mounts into
   * @param {object} [o] {path, text, nonce, label, onChange(docChanged), onSelection(info), onSave()}
   */
  constructor(host, o = {}) {
    this.kind = EDITOR_KIND;
    this.host = host;
    this.nonce = readNonce(o.nonce);
    this.label = o.label || "Code editor";
    this.onChange = o.onChange || (() => {});
    this.onSelection = o.onSelection || (() => {});
    this.onSave = o.onSave || (() => {});
    this.view = new EditorView({
      state: this.createState(o.text || "", o.path || ""),
      parent: host,
    });
  }

  extensions(path) {
    const self = this;
    const nonce = this.nonce ? [EditorView.cspNonce.of(this.nonce)] : [];
    return [
      Prec.highest(keymap.of([
        { key: "Mod-s", preventDefault: true, run() { self.onSave(); return true; } },
      ])),
      basicSetup,
      EditorState.allowMultipleSelections.of(true),
      search({ top: true }),
      keymap.of([indentWithTab]),
      languageExtensionFor(path),
      syntaxHighlighting(highlight),
      theme,
      nonce,
      EditorView.contentAttributes.of({
        "aria-label": this.label,
        "aria-multiline": "true",
        "data-testid": "editor-content",
      }),
      EditorView.updateListener.of((u) => {
        if (u.docChanged) self.onChange(u);
        if (u.docChanged || u.selectionSet) self.onSelection(self.selectionInfo());
      }),
    ];
  }

  /** Fresh EditorState (own undo history) for one buffer. */
  createState(text, path, readOnly = false, ranges = null) {
    const lock = readOnly ? [EditorState.readOnly.of(true), EditorView.editable.of(false)] : [];
    const doc = String(text ?? "");
    const config = { doc, extensions: [this.extensions(path), lock] };
    const selection = clampSelection(ranges, doc.length);
    if (selection) config.selection = selection;
    return EditorState.create(config);
  }

  /** Real EditorSelection ranges of a state as plain {anchor, head} (multi-cursor safe). */
  rangesOf(state = this.view.state) {
    const main=state.selection.main;
    const ranges=state.selection.ranges.filter(r=>r!==main).slice(0,MAX_RESTORE_RANGES-1);
    ranges.push(main); // final portable range is the primary selection, retained on restore
    return ranges.map(r=>({anchor:r.anchor,head:r.head}));
  }
  scrollPos() {
    const s = this.view.scrollDOM;
    return { top: Math.round(s.scrollTop), left: Math.round(s.scrollLeft) };
  }
  /** Restore viewport scroll; re-applied for two frames because CodeMirror measures lazily. */
  setScroll(top, left) {
    const token = (this._scrollToken = (this._scrollToken || 0) + 1);
    const apply = () => {
      if (token !== this._scrollToken) return;
      const s = this.view.scrollDOM; s.scrollTop = Number(top) || 0; s.scrollLeft = Number(left) || 0;
    };
    apply();
    requestAnimationFrame(() => { apply(); requestAnimationFrame(apply); });
  }

  get state() { return this.view.state; }
  setState(state) { this.view.setState(state); this.onSelection(this.selectionInfo()); }
  getText() { return this.view.state.doc.toString(); }
  focus() { this.view.focus(); }
  undo() { undo(this.view); this.view.focus(); }
  redo() { redo(this.view); this.view.focus(); }
  historyDepth() { return { undo: undoDepth(this.view.state), redo: redoDepth(this.view.state) }; }

  selectionInfo() {
    const s = this.view.state;
    const head = s.selection.main.head;
    const line = s.doc.lineAt(head);
    return { line: line.number, column: head - line.from + 1, ranges: s.selection.ranges.length, length: s.doc.length };
  }

  goTo(line, column = 1) {
    const doc = this.view.state.doc;
    const ln = doc.line(Math.min(Math.max(1, Number(line) || 1), doc.lines));
    const pos = Math.min(ln.from + Math.max(0, (Number(column) || 1) - 1), ln.to);
    this.view.dispatch({ selection: { anchor: pos }, effects: EditorView.scrollIntoView(pos, { y: "center" }) });
    this.view.focus();
  }

  setQuery(searchText, replaceText = "", opts = {}) {
    this.view.dispatch({
      effects: setSearchQuery.of(new SearchQuery({
        search: String(searchText || ""),
        replace: String(replaceText || ""),
        caseSensitive: !!opts.caseSensitive,
        regexp: !!opts.regexp,
        wholeWord: !!opts.wholeWord,
      })),
    });
  }
  findNext() { return findNext(this.view); }
  findPrevious() { return findPrevious(this.view); }
  replaceNext() { return replaceNext(this.view); }
  replaceAll() { return replaceAll(this.view); }
  openSearch() { openSearchPanel(this.view); }
  closeSearch() { closeSearchPanel(this.view); }

  destroy() { this.view.destroy(); }
}

export function createNolEditor(host, options) {
  return new NolEditor(host, options);
}

export default createNolEditor;
