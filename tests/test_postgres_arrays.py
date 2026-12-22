import sys
from typing import Any

import pytest
from django import forms
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.forms import SimpleArrayField, SplitArrayField
from django.db import models
from django.http import QueryDict
from django.utils.datastructures import MultiValueDict
from jsonschema import Draft202012Validator

from django_mcp_admin.formdata import FormDataError, encode_form
from django_mcp_admin.readschema import model_field_read_schema
from django_mcp_admin.schema import form_schema, postgres_array_form_fields

STATUS_CHOICES = [("new", "New"), ("done", "Done")]


class ArrayForm(forms.Form):
    groups = SimpleArrayField(forms.CharField(max_length=20), required=False, max_length=3, min_length=1)
    numbers = SimpleArrayField(forms.IntegerField(min_value=0), delimiter="|", required=False)
    statuses = SimpleArrayField(forms.ChoiceField(choices=STATUS_CHOICES), required=False)
    tags = forms.MultipleChoiceField(choices=STATUS_CHOICES, required=False)
    pair = SplitArrayField(forms.CharField(required=False), size=2, required=False)


def bind(values: dict[str, Any]) -> forms.Form:
    post = QueryDict(mutable=True)
    files: MultiValueDict[str, Any] = MultiValueDict()
    encode_form(ArrayForm(), values, post, files)
    return ArrayForm(post, files)


def test_array_form_schema() -> None:
    props = form_schema(ArrayForm())["properties"]
    assert props["groups"] == {
        "type": ["array", "null"],
        "items": {"type": "string", "maxLength": 20},
        "maxItems": 3,
        "minItems": 1,
        "title": "",
    }
    assert props["numbers"]["items"] == {"type": "integer", "minimum": 0}
    assert props["statuses"]["items"] == {
        "oneOf": [{"const": "new", "title": "New"}, {"const": "done", "title": "Done"}]
    }
    assert props["statuses"]["uniqueItems"] is True
    assert props["tags"]["type"] == ["array", "null"]
    assert props["pair"]["maxItems"] == 2
    Draft202012Validator.check_schema(form_schema(ArrayForm()))


def test_array_round_trip() -> None:
    form = bind(
        {
            "groups": ["sales", "support"],
            "numbers": [1, 2],
            "statuses": ["new", "done"],
            "tags": ["done"],
            "pair": ["a", "b"],
        }
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data["groups"] == ["sales", "support"]
    assert form.cleaned_data["numbers"] == [1, 2]
    assert form.cleaned_data["statuses"] == ["new", "done"]
    assert form.cleaned_data["tags"] == ["done"]
    assert form.cleaned_data["pair"] == ["a", "b"]


def test_array_accepts_legacy_string_and_validates_items() -> None:
    legacy = bind({"groups": "sales,support"})
    assert legacy.is_valid(), legacy.errors
    assert legacy.cleaned_data["groups"] == ["sales", "support"]
    assert not bind({"statuses": ["unknown"]}).is_valid()
    assert not bind({"groups": ["a", "b", "c", "d"]}).is_valid()
    with pytest.raises(FormDataError):
        bind({"groups": [["nested"]]})


def test_array_model_read_schema() -> None:
    field = ArrayField(models.CharField(max_length=255), default=list, blank=True)
    field.set_attributes_from_name("groups")
    assert model_field_read_schema(field) == {
        "type": "array",
        "items": {"type": "string", "maxLength": 255},
        "title": "groups",
    }

    choices = ArrayField(models.CharField(max_length=10, choices=STATUS_CHOICES), size=2, null=True)
    choices.set_attributes_from_name("statuses")
    schema = model_field_read_schema(choices)
    assert schema["type"] == ["array", "null"]
    assert schema["maxItems"] == 2
    assert schema["items"] == {
        "oneOf": [{"const": "new", "title": "New"}, {"const": "done", "title": "Done"}]
    }

    nested = ArrayField(ArrayField(models.IntegerField(null=True)))
    nested.set_attributes_from_name("matrix")
    assert model_field_read_schema(nested)["items"] == {
        "type": "array",
        "items": {"type": ["integer", "null"]},
    }


def test_array_model_formfield_with_choices() -> None:
    field = ArrayField(models.CharField(max_length=10, choices=STATUS_CHOICES), blank=True)
    field.set_attributes_from_name("statuses")
    form_class = type("F", (forms.Form,), {"statuses": field.formfield()})
    assert form_schema(form_class())["properties"]["statuses"]["items"]["oneOf"][0] == {
        "const": "new",
        "title": "New",
    }


def test_without_postgres_module(monkeypatch) -> None:
    monkeypatch.delitem(sys.modules, "django.contrib.postgres.forms.array")
    monkeypatch.delitem(sys.modules, "django.contrib.postgres.fields.array")
    assert postgres_array_form_fields() == ()
    field = models.CharField(max_length=5)
    field.set_attributes_from_name("plain")
    assert model_field_read_schema(field)["type"] == "string"
