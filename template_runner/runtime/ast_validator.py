import ast


class SecurityError(Exception):
    """Исключение при попытке обхода песочницы."""


class CodeSandboxValidator(ast.NodeVisitor):
    """AST-анализатор, проверяющий код на опасные конструкции до его передачи в exec()."""

    # Запрещенные имена атрибутов, используемые для интроспекции и обхода
    FORBIDDEN_ATTRS = frozenset(
        {
            "__subclasses__",
            "__bases__",
            "__mro__",
            "__class__",
            "__globals__",
            "__code__",
            "__closure__",
            "__dict__",
            "__builtins__",
            "__traceback__",
            "__loader__",
            "__spec__",
            "__import__",
            "tb_frame",
            "tb_next",
            "gi_frame",
            "gi_code",
            "gi_yieldfrom",
            "cr_frame",
            "cr_code",
            "cr_await",
            "ag_frame",
            "ag_code",
            "ag_await",
            "f_builtins",
            "f_globals",
            "f_locals",
            "f_back",
            "f_code",
        }
    )
    ALLOWED_DUNDER_ATTRS: frozenset[str] = frozenset()

    def visit_Attribute(self, node: ast.Attribute):
        if node.attr in self.FORBIDDEN_ATTRS or (
            node.attr.startswith("__") and node.attr.endswith("__") and node.attr not in self.ALLOWED_DUNDER_ATTRS
        ):
            raise SecurityError(f"Использование атрибута '{node.attr}' запрещено в целях безопасности.")
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name):
        # Запрещаем прямое обращение к внутренним встроенным переменным
        if node.id.startswith("__") and node.id.endswith("__"):
            if node.id not in ("__name__", "__doc__"):
                raise SecurityError(f"Обращение к системному имени '{node.id}' запрещено.")
        self.generic_visit(node)
