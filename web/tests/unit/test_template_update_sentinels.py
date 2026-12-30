from web.schemas.templates_schema import UpdateTmpSchema


def test_explicit_zero_skips_libraries():
    fields = {"proto_python_lib": 0, "sub_required_libs": 0}
    model = UpdateTmpSchema(proto_python_lib=0, sub_required_libs=0)
    assert model.model_dump(exclude_unset=True) == fields
