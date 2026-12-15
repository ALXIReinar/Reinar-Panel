import base64
from dataclasses import dataclass

from template_runner import BASE_ALLOWED_PACKAGES


@dataclass
class TemplateStatuses:
    system: int = 1
    custom: int = 2


# Штатный список библиотек исполнителя подписок (см. web/sub/docker-compose.yml и web/sub/api/CLAUDE.md).
_EXTRACTOR_PROBE_NODE_DEFAULTS = {
    'node_public_key': base64.b64encode(bytes(range(32))).decode('ascii'),
    'node_hash_salt': 'extractor-validation-salt',
    'node_psk_salt': 'extractor-validation-psk',
    'node_ipv4_subnet': '172.31.0.0/16',
    'node_ipv6_subnet': 'fd42:7265:696e::/64',
    'node_hop_start': 10000,
    'node_hop_end': 10002,
    'node_proto_port': 443,
    'node_sni': 'example.com',
    'node_method': '2022-blake3-aes-256-gcm',
    'node_ss_method': '2022-blake3-aes-256-gcm',
    'sub_link_fp': 'chrome',
    'sub_link_grpc_mode': 'multi',
}
_EXTRACTOR_PROBE_USERS = (
    ('00000000-0000-4000-8000-000000000001', '1'),
    ('00000000-0000-4000-8000-000000000002', '2'),
)
_COMMON_NODE_EXTRA_LIBS = frozenset(
    {'yaml', 'secrets', 'hashlib', 'uuid', 'base64', 'ipaddress', 'cryptography', 'time'}
)
_NODE_ONLY_PERMITTED_LIBS = frozenset({'grpc', 'xtlsapi', 'google'})
_NODE_RUNNER_ALLOWED_LIBS = BASE_ALLOWED_PACKAGES | _COMMON_NODE_EXTRA_LIBS | _NODE_ONLY_PERMITTED_LIBS
_DEFAULT_SUB_RUNNER_ALLOWED_LIBS = BASE_ALLOWED_PACKAGES | frozenset(
    {'base64', 'urllib', 'cryptography', 'hashlib', 'uuid', 'ipaddress', 'ast', 'random'}
)
