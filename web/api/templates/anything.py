from dataclasses import dataclass


@dataclass
class TemplateStatuses:
    system: int = 1
    custom: int = 2


_EXTRACTOR_PROBE_USERS = (
    ('00000000-0000-4000-8000-000000000001', '1'),
    ('00000000-0000-4000-8000-000000000002', '2'),
)
