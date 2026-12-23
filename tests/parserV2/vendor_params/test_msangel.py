"""MSAngel workflows: input errors are ``ParamsError``s."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import cast

import pytest

from apb2.parserV2.vendor_params.parsers.msangel import extract_params
from apb2.parserV2.vendor_params.parsers.shared.errors import ParamsError

WORKFLOW = Path(__file__).resolve().parents[1] / "data" / "msangel" / "param_0..json"
PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"

type Json = dict[str, object]


def _workflow() -> Json:
    return cast("Json", json.loads(WORKFLOW.read_text(encoding="utf-8")))


def _operations(workflow: Json) -> list[Json]:
    return cast("list[Json]", workflow["operations"])


def _form(workflow: Json) -> Json:
    """The Mascot ``paramMap`` of the committed workflow's one search operation."""
    engines = cast("list[list[Json]]", _operations(workflow)[0]["searchEnginesWithForms"])
    return cast("Json", engines[0][1]["paramMap"])


def _length_filter(workflow: Json) -> Json:
    validation = cast("Json", _operations(workflow)[1]["validationConfig"])
    return cast("list[Json]", validation["psmFilters"])[0]


def _form_with(key: str, value: str | None) -> bytes:
    """The committed workflow with one Mascot entry replaced; ``None`` drops it."""
    workflow = _workflow()
    form = _form(workflow)
    assert key in form, key
    if value is None:
        del form[key]
    else:
        form[key] = value
    return json.dumps(workflow).encode()


def _validation_with(key: str, value: object) -> bytes:
    workflow = _workflow()
    cast("Json", _operations(workflow)[1]["validationConfig"])[key] = value
    return json.dumps(workflow).encode()


def _without_threshold() -> bytes:
    workflow = _workflow()
    del _length_filter(workflow)["threshold"]
    return json.dumps(workflow).encode()


def _threshold(value: str) -> bytes:
    workflow = _workflow()
    _length_filter(workflow)["threshold"] = value
    return json.dumps(workflow).encode()


def _engines(value: object) -> bytes:
    workflow = _workflow()
    _operations(workflow)[0]["searchEnginesWithForms"] = value
    return json.dumps(workflow).encode()


@pytest.mark.parametrize(
    ("content", "message"),
    [
        pytest.param(_form_with("TOL", None), "lacks 'TOL'", id="missing precursor tolerance"),
        pytest.param(_form_with("ITOLU", None), "lacks 'ITOLU'", id="missing fragment unit"),
        pytest.param(_form_with("CLE", None), "lacks 'CLE'", id="missing enzyme"),
        pytest.param(_form_with("PFA", None), "lacks 'PFA'", id="missing missed cleavages"),
        pytest.param(_form_with("TOL", "ten"), "TOL must be a number", id="text tolerance"),
        pytest.param(_form_with("PFA", "two"), "PFA must be a number", id="text missed cleavages"),
        pytest.param(
            _form_with("PFA", "inf"), "PFA must be a finite number", id="infinite missed cleavages"
        ),
        pytest.param(
            _validation_with("psmExpectedFdr", "one"),
            "psmExpectedFdr must be a number",
            id="text PSM FDR",
        ),
        pytest.param(
            _threshold("seven"),
            "PEP_SEQ_LENGTH threshold must be a number",
            id="text length threshold",
        ),
        pytest.param(_without_threshold(), "lacks 'threshold'", id="missing length threshold"),
        pytest.param(
            _validation_with("psmFilters", 7), "psmFilters must be a list", id="filters no list"
        ),
        pytest.param(_engines([["Mascot"]]), r"\[name, form\] pairs", id="engine without form"),
        pytest.param(
            _engines([["Mascot", "form"]]), "form must be a mapping", id="engine form no mapping"
        ),
        pytest.param(
            (PROTEOBENCH_PARAMS / "DIANN_1.7.16.log.txt").read_bytes(),
            "not an MSAngel parameter file",
            id="DIA-NN log",
        ),
        pytest.param(
            (PROTEOBENCH_PARAMS / "sage_parameterfile.json").read_bytes(),
            "not an MSAngel parameter file",
            id="Sage JSON",
        ),
        pytest.param(b"\x1f\x8b\x08\x00\xff\xfe\x00", "must be UTF-8 text", id="binary bytes"),
    ],
)
def test_a_missing_or_malformed_field_is_a_params_error(content: bytes, message: str) -> None:
    """An input error, not a KeyError, TypeError or JSON error escaping the parser."""
    with pytest.raises(ParamsError, match=message):
        extract_params(io.BytesIO(content))


@pytest.mark.parametrize(
    ("method", "expected"),
    [(None, None), ("NONE", "No normalization"), ("MEDIAN_RATIO", "MEDIAN_RATIO")],
)
def test_the_master_map_normalization_is_reported(method: str | None, expected: str | None) -> None:
    workflow = _workflow()
    if method is not None:
        _operations(workflow).append(
            {
                "quantitationConfig": {
                    "lfqConfig": {
                        "masterMapCreationConfig": {
                            "normalizationMethod": {"prettyString": method, "value": method}
                        }
                    }
                }
            }
        )

    params = extract_params(io.BytesIO(json.dumps(workflow).encode()))

    assert params.abundance_normalization_ions == expected
