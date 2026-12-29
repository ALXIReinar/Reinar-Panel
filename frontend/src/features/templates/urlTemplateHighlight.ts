import type { Extension } from '@codemirror/state';
import { Decoration, EditorView, MatchDecorator, ViewPlugin } from '@codemirror/view';

// Подсветка двойных маркеров конфига {{key___subkey}} и одиночных аргументов {user_uuid}
const placeholderMatcher = new MatchDecorator({
  regexp: /\{\{[^}]+\}\}|\{[a-zA-Z0-9_]+\}/g,
  decoration: (match) => {
    const token = match[0] ?? '';
    const className = token.startsWith('{{') ? 'cm-tpl-config-var' : 'cm-tpl-runtime-var';
    return Decoration.mark({ class: className });
  },
});

const placeholderPlugin = ViewPlugin.fromClass(
  class {
    decorations;
    constructor(view: EditorView) {
      this.decorations = placeholderMatcher.createDeco(view);
    }
    update(update: Parameters<MatchDecorator['updateDeco']>[0]) {
      this.decorations = placeholderMatcher.updateDeco(update, this.decorations);
    }
  },
  {
    decorations: (instance) => instance.decorations,
  },
);

const placeholderTheme = EditorView.theme({
  '.cm-tpl-config-var': {
    color: 'var(--status-info)',
    backgroundColor: 'var(--status-info-bg)',
    borderRadius: '3px',
    padding: '0 2px',
    fontWeight: '600',
  },
  '.cm-tpl-runtime-var': {
    color: 'var(--status-warn)',
    backgroundColor: 'var(--status-warn-bg)',
    borderRadius: '3px',
    padding: '0 2px',
    fontWeight: '600',
  },
});

export const urlTemplateExtensions: Extension[] = [
  placeholderPlugin,
  placeholderTheme,
  EditorView.lineWrapping,
];
