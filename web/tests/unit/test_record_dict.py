"""Юнит-тесты для RecordDict (бэклог J1) в сервисе web."""

from types import MappingProxyType

import pytest
from pydantic import BaseModel, Field, ValidationError

from web.utils.anything import RecordDict


class _SingleResponse(BaseModel):
    success: bool = True
    item: RecordDict = Field(description='Запись из БД')
    extra: RecordDict | None = None
    items: list[RecordDict] = Field(default_factory=list)


def test_accepts_plain_dict_and_optional_none():
    model = _SingleResponse(item={'id': 1, 'title': 'alpha'}, extra=None, items=[{'id': 2}])
    assert model.item == {'id': 1, 'title': 'alpha'}
    assert model.extra is None
    assert model.items == [{'id': 2}]


def test_converts_mapping_to_dict():
    """Ловит отсутствие BeforeValidator: read-only Mapping не является dict в Pydantic v2."""
    proxy = MappingProxyType({'id': 7, 'active': True})
    model = _SingleResponse(item=proxy, items=[MappingProxyType({'id': 8})])
    assert type(model.item) is dict
    assert model.item == {'id': 7, 'active': True}
    assert model.items == [{'id': 8}]


@pytest.mark.parametrize('bad_value', [[('id', 1)], 'not-a-dict', 123, None, [1, 2]])
def test_rejects_non_mapping_values(bad_value):
    """Ловит наивный dict(v): список пар [('id', 1)] и примитивы должны давать ValidationError."""
    with pytest.raises(ValidationError):
        _SingleResponse(item=bad_value)


def test_generates_openapi_object_schema():
    schema = _SingleResponse.model_json_schema()
    assert schema['properties']['item']['type'] == 'object'
