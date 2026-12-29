import { cn } from '@/utils/cn';
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands';
import { json } from '@codemirror/lang-json';
import { python } from '@codemirror/lang-python';
import { yaml } from '@codemirror/lang-yaml';
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language';
import {
  Compartment,
  EditorState,
  type Extension,
  StateEffect,
  StateField,
} from '@codemirror/state';
import {
  Decoration,
  type DecorationSet,
  EditorView,
  drawSelection,
  highlightActiveLine,
  keymap,
  lineNumbers,
} from '@codemirror/view';
import { tags } from '@lezer/highlight';
import { type Ref, useEffect, useImperativeHandle, useRef } from 'react';

export type CodeLanguage = 'json' | 'yaml' | 'python' | 'plain';

export interface CodeEditorHandle {
  insertAtCursor: (text: string) => void;
  focus: () => void;
  scrollToLine: (lineNumber: number) => void;
}

const setFlashLineEffect = StateEffect.define<number | null>();

const flashLineField = StateField.define<DecorationSet>({
  create() {
    return Decoration.none;
  },
  update(decorations, tr) {
    let next = decorations.map(tr.changes);
    for (const effect of tr.effects) {
      if (effect.is(setFlashLineEffect)) {
        const lineNum = effect.value;
        if (lineNum === null || lineNum < 1 || lineNum > tr.state.doc.lines) {
          next = Decoration.none;
        } else {
          const line = tr.state.doc.line(lineNum);
          next = Decoration.set([Decoration.line({ class: 'cm-flash-line' }).range(line.from)]);
        }
      }
    }
    return next;
  },
  provide: (field) => EditorView.decorations.from(field),
});

interface CodeEditorProps {
  value: string;
  onChange?: (next: string) => void;
  language?: CodeLanguage;
  readOnly?: boolean;
  minHeight?: string;
  extraExtensions?: Extension[];
  className?: string;
  ariaLabel?: string;
  editorRef?: Ref<CodeEditorHandle>;
}

const baseTheme = EditorView.theme({
  '&': {
    backgroundColor: 'var(--bg-elevated)',
    color: 'var(--text-primary)',
    fontFamily: '"IBM Plex Mono", ui-monospace, SFMono-Regular, monospace',
    fontSize: '13.5px',
    lineHeight: '1.6',
  },
  '.cm-content': {
    fontFamily: '"IBM Plex Mono", ui-monospace, SFMono-Regular, monospace',
    padding: '12px 0',
    caretColor: 'var(--text-primary)',
  },
  /* Явный цвет и толщина курсора для drawSelection() в dark и light темах */
  '.cm-cursor, .cm-dropCursor': {
    borderLeftColor: 'var(--brand-primary) !important',
    borderLeftWidth: '2px !important',
  },
  '&.cm-focused .cm-cursor': {
    borderLeftColor: 'var(--brand-primary) !important',
  },
  '.cm-gutters': {
    backgroundColor: 'var(--bg-surface)',
    color: 'var(--text-muted)',
    borderRight: '1px solid var(--border-subtle)',
    minWidth: '42px',
  },
  '.cm-activeLine': {
    backgroundColor: 'rgba(227, 32, 58, 0.07)',
  },
  '.cm-flash-line': {
    backgroundColor: 'rgba(227, 32, 58, 0.24) !important',
    transition: 'background-color 0.6s ease-out',
  },
  '.cm-activeLineGutter': {
    backgroundColor: 'var(--bg-hover)',
    color: 'var(--text-primary)',
  },
  '&.cm-focused': {
    outline: 'none',
  },
  '.cm-selectionBackground, ::selection': {
    backgroundColor: 'rgba(227, 32, 58, 0.25) !important',
  },
  '.cm-scroller': {
    overflow: 'auto',
  },
});

const opsHighlightStyle = HighlightStyle.define([
  { tag: tags.keyword, color: 'var(--brand-hover)', fontWeight: '600' },
  { tag: tags.propertyName, color: 'var(--status-info)' },
  { tag: tags.string, color: 'var(--status-ok)' },
  { tag: tags.number, color: 'var(--status-warn)' },
  { tag: tags.bool, color: 'var(--brand-primary)' },
  { tag: tags.null, color: 'var(--text-muted)' },
  { tag: tags.comment, color: 'var(--text-muted)', fontStyle: 'italic' },
]);

function getLanguageExtension(language: CodeLanguage): Extension {
  if (language === 'json') {
    return json();
  }
  if (language === 'yaml') {
    return yaml();
  }
  if (language === 'python') {
    return python();
  }
  return [];
}

export function CodeEditor({
  value,
  onChange,
  language = 'plain',
  readOnly = false,
  minHeight = '320px',
  extraExtensions,
  className,
  ariaLabel,
  editorRef,
}: CodeEditorProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const viewRef = useRef<EditorView | null>(null);
  const onChangeRef = useRef(onChange);
  const langCompRef = useRef(new Compartment());
  const readOnlyCompRef = useRef(new Compartment());
  const extraCompRef = useRef(new Compartment());
  const initialRef = useRef({ value, language, readOnly, extraExtensions, ariaLabel });
  const flashTimerRef = useRef<number | null>(null);
  onChangeRef.current = onChange;

  useImperativeHandle(
    editorRef,
    () => ({
      insertAtCursor(text: string) {
        const view = viewRef.current;
        if (!view || view.state.readOnly) {
          return;
        }
        const sel = view.state.selection.main;
        view.dispatch({
          changes: { from: sel.from, to: sel.to, insert: text },
          selection: { anchor: sel.from + text.length },
        });
        view.focus();
      },
      focus() {
        viewRef.current?.focus();
      },
      scrollToLine(lineNumber: number) {
        const view = viewRef.current;
        if (!view) {
          return;
        }
        const clamped = Math.max(1, Math.min(lineNumber, view.state.doc.lines));
        const line = view.state.doc.line(clamped);
        view.dispatch({
          selection: { anchor: line.from },
          effects: [
            setFlashLineEffect.of(clamped),
            EditorView.scrollIntoView(line.from, { y: 'center' }),
          ],
        });
        window.requestAnimationFrame(() => {
          const dom = view.domAtPos(line.from).node;
          const el = dom instanceof HTMLElement ? dom : dom.parentElement;
          el?.scrollIntoView({ behavior: 'smooth', block: 'center' });
        });
        if (flashTimerRef.current !== null) {
          window.clearTimeout(flashTimerRef.current);
        }
        flashTimerRef.current = window.setTimeout(() => {
          viewRef.current?.dispatch({ effects: setFlashLineEffect.of(null) });
          flashTimerRef.current = null;
        }, 1400);
      },
    }),
    [],
  );

  useEffect(() => {
    const parent = containerRef.current;
    if (!parent) {
      return;
    }
    const init = initialRef.current;

    const state = EditorState.create({
      doc: init.value,
      extensions: [
        lineNumbers(),
        drawSelection(),
        history(),
        highlightActiveLine(),
        flashLineField,
        keymap.of([...defaultKeymap, ...historyKeymap]),
        baseTheme,
        syntaxHighlighting(opsHighlightStyle),
        EditorView.contentAttributes.of(init.ariaLabel ? { 'aria-label': init.ariaLabel } : {}),
        langCompRef.current.of(getLanguageExtension(init.language)),
        readOnlyCompRef.current.of([
          EditorState.readOnly.of(init.readOnly),
          EditorView.editable.of(!init.readOnly),
        ]),
        extraCompRef.current.of(init.extraExtensions ?? []),
        EditorView.updateListener.of((update) => {
          if (update.docChanged && onChangeRef.current) {
            onChangeRef.current(update.state.doc.toString());
          }
        }),
      ],
    });

    const view = new EditorView({ state, parent });
    viewRef.current = view;

    return () => {
      if (flashTimerRef.current !== null) {
        window.clearTimeout(flashTimerRef.current);
      }
      view.destroy();
      viewRef.current = null;
    };
  }, []);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) {
      return;
    }
    const current = view.state.doc.toString();
    if (value !== current) {
      view.dispatch({
        changes: { from: 0, to: current.length, insert: value },
      });
    }
  }, [value]);

  useEffect(() => {
    viewRef.current?.dispatch({
      effects: langCompRef.current.reconfigure(getLanguageExtension(language)),
    });
  }, [language]);

  useEffect(() => {
    viewRef.current?.dispatch({
      effects: readOnlyCompRef.current.reconfigure([
        EditorState.readOnly.of(readOnly),
        EditorView.editable.of(!readOnly),
      ]),
    });
  }, [readOnly]);

  useEffect(() => {
    viewRef.current?.dispatch({
      effects: extraCompRef.current.reconfigure(extraExtensions ?? []),
    });
  }, [extraExtensions]);

  return (
    <div
      ref={containerRef}
      style={{ minHeight }}
      className={cn(
        'overflow-hidden rounded-md border border-border-strong bg-elevated [&_.cm-editor]:min-h-[inherit] [&_.cm-scroller]:min-h-[inherit]',
        readOnly ? 'opacity-80 grayscale-[15%]' : undefined,
        className,
      )}
    />
  );
}
