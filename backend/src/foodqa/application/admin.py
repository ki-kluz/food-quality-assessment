"""Validate catalog files and rule updates before opening the write transaction."""

import json
import re
from bisect import bisect_left
from decimal import Decimal, InvalidOperation
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictBool

from foodqa.domain import normalize_catalog_name


class BadCatalog(ValueError):
    def __init__(self, line: int):
        self.line = line


class BadRules(ValueError):
    pass


def label(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("Expected a non-empty text value")
    value.encode("utf-8", errors="strict")
    return value.strip()


def percentage(value: object) -> Decimal:
    if type(value) not in (int, Decimal):
        raise ValueError("Expected a JSON number")
    number = Decimal(value)
    if not number.is_finite() or not 0 <= number <= 100:
        raise ValueError("Expected 0–100")
    # Rule values travel through JSON numbers and the Mini App's Number inputs.
    wire_value = Decimal(str(float(number))) if number else Decimal(0)
    if wire_value != number:
        raise ValueError("Value cannot round-trip through the scoring rules interface")
    return wire_value


Label = Annotated[str, BeforeValidator(label)]
Percentage = Annotated[Decimal, BeforeValidator(percentage)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Category(Record):
    name: Label
    weight: Percentage


class ImportIngredient(Record):
    id: Label
    name: Label
    is_e_additive: StrictBool
    base_penalty: Percentage
    categories: list[Category] = Field(min_length=1)


class IngredientRule(Record):
    id: Label
    base_penalty: Percentage
    categories: list[Label] = Field(min_length=1)


class Rules(Record):
    ingredients: list[IngredientRule]
    categories: list[Category]


def unique_fields(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON property")
    return result


def reject_constant(value: str):
    raise ValueError("Expected a JSON number")


DECODER = json.JSONDecoder(parse_float=Decimal, parse_constant=reject_constant,
                           object_pairs_hook=unique_fields)
SPACE = re.compile(r"[ \t\r\n]*")


def parse_catalog(source: str) -> list[tuple[int, ImportIngredient, str]]:
    newlines = [i for i, ch in enumerate(source) if ch == "\n"]

    def line_at(index: int) -> int:
        return bisect_left(newlines, index) + 1

    pos = SPACE.match(source).end()
    if source[pos:pos + 1] != "[":
        raise BadCatalog(line_at(pos))
    ids, names, weights = set(), set(), {}
    records = []
    while True:
        pos = SPACE.match(source, pos + 1).end()
        line = line_at(pos)
        try:
            data, end = DECODER.raw_decode(source, pos)
            item = ImportIngredient.model_validate(data)
            key = normalize_catalog_name(item.name)
            if item.id in ids or key in names:
                raise BadCatalog(line)
            ids.add(item.id)
            names.add(key)
            category_names = set()
            for category in item.categories:
                if (category.name in category_names or
                        weights.setdefault(category.name, category.weight) != category.weight):
                    raise BadCatalog(line)
                category_names.add(category.name)
            records.append((line, item, key))
        except json.JSONDecodeError as exc:
            raise BadCatalog(exc.lineno) from exc
        except (ValueError, InvalidOperation, RecursionError) as exc:
            raise BadCatalog(line) from exc
        pos = SPACE.match(source, end).end()
        delimiter = source[pos:pos + 1]
        if delimiter == "]":
            end = SPACE.match(source, pos + 1).end()
            if end != len(source):
                raise BadCatalog(line_at(end))
            return records
        if delimiter != ",":
            raise BadCatalog(line_at(pos))


def parse_rules(source: str) -> Rules:
    try:
        rules = Rules.model_validate(DECODER.decode(source))
        ids = [item.id for item in rules.ingredients]
        categories = [item.name for item in rules.categories]
        if (not ids and not categories or len(ids) != len(set(ids)) or
                len(categories) != len(set(categories)) or
                any(len(item.categories) != len(set(item.categories)) for item in rules.ingredients)):
            raise ValueError("Expected unique non-empty changes")
        return rules
    except (ValueError, InvalidOperation, RecursionError) as exc:
        raise BadRules from exc
