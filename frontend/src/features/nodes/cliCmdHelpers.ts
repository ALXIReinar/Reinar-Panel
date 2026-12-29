interface CliCommandVnodeContext {
  service_name?: string | null;
  config_path?: string | null;
  proto_port?: number | null;
  metrics_port?: number | null;
}

interface ResolvedCliCommand {
  resolved: string;
  unresolvedTokens: string[];
  hasUnresolved: boolean;
}

const PLACEHOLDER_RE = /\{([a-zA-Z0-9_]+)\}/g;

/**
 * Подставляет системные поля виртуальной ноды ({service_name}, {config_path},
 * {proto_port}, {metrics_port}) в шаблон CLI-команды.
 * Если остались неразрешённые плейсхолдеры или фигурные скобки, выставляет hasUnresolved=true.
 */
export function resolveCliCommand(cmd: string, vnode: CliCommandVnodeContext): ResolvedCliCommand {
  const values: Record<string, string | null> = {
    service_name: vnode.service_name?.trim() ? vnode.service_name.trim() : null,
    config_path: vnode.config_path?.trim() ? vnode.config_path.trim() : null,
    proto_port: vnode.proto_port != null ? String(vnode.proto_port) : null,
    metrics_port: vnode.metrics_port != null ? String(vnode.metrics_port) : null,
  };

  const unresolvedSet = new Set<string>();
  const resolved = cmd.replace(PLACEHOLDER_RE, (match, token: string) => {
    const replacement = values[token];
    if (replacement != null) {
      return replacement;
    }
    unresolvedSet.add(token);
    return match;
  });

  const unresolvedTokens = [...unresolvedSet];
  const hasUnresolved = unresolvedTokens.length > 0 || /[{}]/.test(resolved);

  return { resolved, unresolvedTokens, hasUnresolved };
}
