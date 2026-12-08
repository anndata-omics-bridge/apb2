"""quantms input errors; test_new_vendors.py tests the values it reads."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest

from apb2.api import ParamsError
from apb2.parserV2.vendor_params.parsers.quantms import extract_params

PROTEOBENCH_PARAMS = Path(__file__).resolve().parent / "params"
QUANTMS_SETTINGS = Path(__file__).resolve().parents[1] / "data" / "quantms" / "param_1..yml"


@pytest.mark.parametrize(
    ("versions_name", "message"),
    [
        pytest.param("DIANN_1.7.16.log.txt", "not a quantms YAML", id="DIA-NN log"),
        pytest.param("Spectronaut_dynamic.txt", "not a quantms YAML", id="Spectronaut settings"),
    ],
)
def test_a_file_of_another_format_as_the_versions_file_is_a_params_error(
    versions_name: str, message: str
) -> None:
    """An input error, not a YAML ScannerError escaping the parser."""
    versions = BytesIO((PROTEOBENCH_PARAMS / versions_name).read_bytes())

    with pytest.raises(ParamsError, match=message):
        extract_params(versions, QUANTMS_SETTINGS)
