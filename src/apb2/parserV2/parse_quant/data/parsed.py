"""The result of one parse: final axes, canonical layers, and their composition.

Layer values have already been converted to their declared numeric or categorical meaning.
A layer is held as its stored cells, long, and becomes a wide frame only when a consumer or a
writer asks for it, one layer at a time. Writers only map these storage-neutral values into a
physical backend, which is why this module knows nothing about matrices, pandas indexes, or
AnnData.

``JsonScalar`` and ``JsonValue`` are declared here rather than imported: provenance crosses
this boundary as data, and a shared parent module holding the alias would force this child
to import upward. The identical shape in ``parameters/level.py`` is the input side of the
same value, not duplicated behaviour.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal, cast

import polars as pl

from apb2.parserV2.parse_quant.data.layer_columns import (
    OBS_POS,
    VALUE,
    VAR_POS,
    ObservationGrid,
    observation_labels,
)

# Ruff RUF036 wants ``None`` last; the specification's ordering is otherwise identical.
type JsonScalar = bool | int | float | str | None
type JsonValue = JsonScalar | list[JsonValue] | dict[str, JsonValue]
"""A value JSON can hold: a scalar, a list of values, or an object with text keys.

Parse records (``uns``), ``metadata`` sections and ``export_uns`` hold these values.

Example:
    >>> from apb2.api import JsonValue
    >>> record: JsonValue = {"provenance": {"input_files": []}, "summary": [{"value": 0}]}
    >>> record["summary"]
    [{'value': 0}]
"""
type ParsedLevelName = str
type NumericLayerType = Literal["number", "integer"]


@dataclass(slots=True)
class ObsFinal:
    """The public observation axis: authored keys plus retained output metadata."""

    frame: pl.DataFrame
    # pl.DataFrame({"sample": ["A", "B", "C"]})

    key_columns: tuple[str, ...]
    # ("sample",)


@dataclass(slots=True)
class VarFinal:
    """The public variable axis: authored keys, retained metadata, and column roles."""

    frame: pl.DataFrame
    # pl.DataFrame({
    #     "ProForma_ion": ["PEPM[UNIMOD:35]IDE/2", "OTHER/3"],
    #     "genes": ["GENE1", "GENE2"],
    # })

    key_columns: tuple[str, ...]
    # ("ProForma_ion",)

    roles: dict[str, str] = field(default_factory=dict)
    # {"protein_assignment": "Protein_Group"}


@dataclass(frozen=True, slots=True)
class LevelHierarchy:
    """Ordered level identities, expressed as var columns or semantic role names.

    Levels run from fine to coarse. A level's identity names the var column holding its
    feature keys, either directly or as a role in ``ParsedLevel.var.roles``. The hierarchy is
    self-contained: a result persists it whole, so it needs no packaged configuration to be
    read.

    Attributes:
        name: The hierarchy's name, such as ``lfq``.
        identities: ``(level, identity)`` pairs from fine to coarse; an identity is a var
            column name or a semantic role such as ``protein_assignment``.

    Raises:
        ValueError: ``name`` is empty, there is no level, a level repeats, or a level or
            identity is empty.

    Example:
        >>> from apb2.api import LevelHierarchy
        >>> hierarchy = LevelHierarchy(
        ...     "lfq", (("peptidoform_ion", "ProForma_ion"), ("protein", "protein_assignment"))
        ... )
        >>> hierarchy.level_names
        ('peptidoform_ion', 'protein')
    """

    name: str
    identities: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        names = self.level_names
        if not self.name or not names or len(names) != len(set(names)):
            raise ValueError("a hierarchy requires a name and unique ordered levels")
        if any(not level or not identity for level, identity in self.identities):
            raise ValueError("hierarchy levels and identities must be nonempty")

    @property
    def level_names(self) -> tuple[str, ...]:
        """Return levels from fine to coarse.

        Example:
            >>> from apb2.api import LevelHierarchy
            >>> LevelHierarchy("psm", (("psm", "PSM"), ("peptide", "ProForma_peptide"))).level_names
            ('psm', 'peptide')
        """
        return tuple(level for level, _identity in self.identities)

    def key(self, level: str, var: VarFinal) -> str:
        """Resolve one identity against this axis's typed roles.

        An identity that is a role in ``var.roles`` resolves to that role's column; any other
        identity is the column name itself.

        Args:
            level: A level of this hierarchy.
            var: The level's variable axis, ``ParsedLevel.var``.

        Returns:
            The name of the var column that holds the level's feature keys.

        Raises:
            KeyError: ``level`` is not a level of this hierarchy.

        Example:
            >>> import polars as pl
            >>> from apb2.api import LevelHierarchy, ParsedLevel
            >>> level = ParsedLevel.build(
            ...     pl.DataFrame({"sample": ["A"]}),
            ...     ("sample",),
            ...     pl.DataFrame({"Protein.Group": ["P1"]}),
            ...     ("Protein.Group",),
            ...     {"protein_assignment": "Protein.Group"},
            ...     primary_layer="Intensity",
            ...     abundance={"Intensity": pl.DataFrame({"A": [1.0]})},
            ... )
            >>> hierarchy = LevelHierarchy("lfq", (("protein", "protein_assignment"),))
            >>> hierarchy.key("protein", level.var)
            'Protein.Group'
        """
        identity = dict(self.identities)[level]
        return var.roles.get(identity, identity)

    def as_json(self) -> dict[str, JsonValue]:
        """Return the self-contained persisted hierarchy.

        Returns:
            The name and the ``[level, identity]`` pairs, as ``from_json()`` reads them.

        Example:
            >>> from apb2.api import LevelHierarchy
            >>> LevelHierarchy("lfq", (("protein", "protein_assignment"),)).as_json()
            {'name': 'lfq', 'identities': [['protein', 'protein_assignment']]}
        """
        return {"name": self.name, "identities": [list(pair) for pair in self.identities]}

    @classmethod
    def from_json(cls, value: JsonValue) -> LevelHierarchy:
        """Validate a persisted hierarchy without consulting packaged configurations.

        Args:
            value: A hierarchy as ``as_json()`` returns it.

        Returns:
            The hierarchy ``value`` describes.

        Raises:
            ValueError: ``value`` is not an object with a text ``name`` and ``identities`` as
                pairs of text, or fails the checks of the class itself.

        Example:
            >>> from apb2.api import LevelHierarchy
            >>> stored = {"name": "lfq", "identities": [["protein", "protein_assignment"]]}
            >>> LevelHierarchy.from_json(stored).level_names
            ('protein',)
        """
        if not isinstance(value, dict) or not isinstance(value.get("name"), str):
            raise ValueError("hierarchy must have a text name")
        pairs = value.get("identities")
        if not isinstance(pairs, list) or any(
            not isinstance(pair, list)
            or len(pair) != 2
            or any(not isinstance(item, str) for item in pair)
            for pair in pairs
        ):
            raise ValueError("hierarchy identities must be ordered pairs of strings")
        return cls(
            cast(str, value["name"]),
            tuple((pair[0], pair[1]) for pair in cast(list[list[str]], pairs)),
        )


class MeasurementLayerRole:
    """A quantitative layer that participates in matrix occupancy checks."""

    __slots__ = ()

    def occupancy_candidates(
        self,
        layer_name: str,
        encoded_values: pl.DataFrame,
        /,
    ) -> dict[str, pl.DataFrame]:
        """Contribute this measurement to the occupancy comparison."""
        return {layer_name: encoded_values}

    def accepts_primary_layer(self) -> bool:
        """A measurement may define the primary quantitative matrix."""
        return True

    def persisted_name(self) -> Literal["measurement"]:
        """Return the stable storage name for this role."""
        return "measurement"


class AuxiliaryLayerRole:
    """A numeric diagnostic layer that is exempt from matrix occupancy checks."""

    __slots__ = ()

    def occupancy_candidates(
        self,
        layer_name: str,
        encoded_values: pl.DataFrame,
        /,
    ) -> dict[str, pl.DataFrame]:
        """Exclude this auxiliary matrix from the occupancy comparison."""
        del layer_name, encoded_values
        return {}

    def accepts_primary_layer(self) -> bool:
        """An auxiliary matrix cannot define the primary quantitative matrix."""
        return False

    def persisted_name(self) -> Literal["auxiliary"]:
        """Return the stable storage name for this role."""
        return "auxiliary"


type FinalLayerRole = MeasurementLayerRole | AuxiliaryLayerRole


@dataclass(frozen=True, slots=True)
class QuantitativeLayerSemantics:
    """A canonical numeric layer and its declared scientific number type."""

    logical_type: NumericLayerType = "number"

    def numeric(self, layer_name: str, values: pl.DataFrame) -> pl.DataFrame:
        """Numbers are already the layer's values."""
        del layer_name
        return values

    def decode(self, values: pl.DataFrame) -> pl.DataFrame:
        """Numbers need no decoding."""
        return values


@dataclass(frozen=True, slots=True)
class CategoricalLayerSemantics:
    """Canonical category codes together with their stable label mapping."""

    categories: tuple[tuple[str, int], ...]
    missing_code: int = -1

    def __post_init__(self) -> None:
        if self.missing_code in {code for _label, code in self.categories}:
            raise ValueError(f"categorical missing code {self.missing_code} is reserved")

    def numeric(self, layer_name: str, values: pl.DataFrame) -> pl.DataFrame:
        """Category codes are not numbers."""
        del values
        raise ValueError(f"layer {layer_name!r} is categorical, not quantitative")

    def decode(self, values: pl.DataFrame) -> pl.DataFrame:
        """Replace codes with their labels; the missing code becomes null."""
        labels = {code: label for label, code in self.categories}
        return values.select(pl.all().replace_strict(labels, default=None, return_dtype=pl.String))


type FinalLayerSemantics = QuantitativeLayerSemantics | CategoricalLayerSemantics


@dataclass(slots=True)
class FinalLayerTable:
    """One matrix, a row per var row and a column per obs row, held as its stored cells.

    ``cells`` names each stored cell by position beside its value; a cell no row names holds
    the layer's fill, null for numbers and the missing code for categories. ``wide()`` builds
    the matrix itself, anew on every call, so only the layer a consumer reads is ever wide.

    Attributes:
        layer_name: The layer's name, such as ``Intensity``.
        cells: The stored cells: ``var_pos`` and ``obs_pos`` (``UInt32``) and ``value``.
        height: The number of var rows.
        labels: One column label per obs row, in obs order.
        role: ``MeasurementLayerRole()``, the default, or ``AuxiliaryLayerRole()`` for a
            numeric diagnostic, such as a count, that cannot be the primary layer and stays
            out of the occupancy comparison.
        semantic_roles: Semantic roles such as ``abundance``.
        semantics: How the values read: numbers, ``number`` or ``integer``, by default, or
            category codes with their labels and missing code.

    Example:
        >>> import polars as pl
        >>> from apb2.api import FinalLayerTable
        >>> layer = FinalLayerTable.from_wide(
        ...     "Intensity", pl.DataFrame({"A": [100.0, None], "B": [120.0, 50.0]})
        ... )
        >>> layer.height, layer.labels
        (2, ('A', 'B'))
        >>> layer.cells.rows()
        [(0, 0, 100.0), (0, 1, 120.0), (1, 1, 50.0)]
    """

    layer_name: str
    # "Intensity"

    cells: pl.DataFrame
    # pl.DataFrame({"var_pos": [0, 0, 1], "obs_pos": [0, 1, 0], "value": [100.0, 120.0, 50.0]})

    height: int
    # 2, the number of var rows

    labels: tuple[str, ...]
    # ("obs_0", "obs_1"), one column label per obs row

    role: FinalLayerRole = field(default_factory=MeasurementLayerRole)
    # MeasurementLayerRole()

    semantic_roles: tuple[str, ...] = ()
    # ("abundance",)

    semantics: FinalLayerSemantics = field(default_factory=QuantitativeLayerSemantics)
    # QuantitativeLayerSemantics(logical_type="number")

    def wide(self) -> pl.DataFrame:
        """Return the matrix: one row per var row and one column per obs row, by position.

        The frame is built anew on every call. A cell no stored row names holds the layer's
        fill: null for numbers, the missing code for categories.

        Returns:
            A frame of ``height`` rows with one column per label, category codes as stored.

        Example:
            >>> import polars as pl
            >>> from apb2.api import FinalLayerTable
            >>> layer = FinalLayerTable.from_wide("Intensity", pl.DataFrame({"A": [1.0, None]}))
            >>> layer.wide().rows()
            [(1.0,), (None,)]
        """
        return ObservationGrid(self.height, self.labels).widen(
            self.cells.get_column(VAR_POS),
            self.cells.get_column(OBS_POS),
            self.cells.get_column(VALUE),
            layer_fill(self.semantics),
        )

    def quantitative_values(self) -> pl.DataFrame:
        """Return the numbers: one row per var row and one column per obs row.

        Returns:
            The wide matrix of a numeric layer, as ``wide()`` builds it.

        Raises:
            ValueError: The layer is categorical.

        Example:
            >>> from pathlib import Path
            >>> from apb2.api import read_parsed_levels
            >>> parsed = read_parsed_levels(Path("results/maxquant_astral.h5mu"))  # doctest: +SKIP
            >>> protein = parsed.levels["protein"]  # doctest: +SKIP
            >>> protein.layers["Intensity"].quantitative_values().shape  # doctest: +SKIP
            (3976, 6)
            >>> protein.layers["Identification_type"].quantitative_values()  # doctest: +SKIP
            Traceback (most recent call last):
            ...
            ValueError: layer 'Identification_type' is categorical, not quantitative
        """
        return self.semantics.numeric(self.layer_name, self.wide())

    def decoded_values(self) -> pl.DataFrame:
        """Return the values with category codes replaced by their labels; numbers unchanged.

        Returns:
            The wide matrix; a categorical layer's missing code becomes null.

        Example:
            >>> from pathlib import Path
            >>> from apb2.api import read_parsed_levels
            >>> parsed = read_parsed_levels(Path("results/maxquant_astral.h5mu"))  # doctest: +SKIP
            >>> layer = parsed.levels["protein"].layers["Identification_type"]  # doctest: +SKIP
            >>> layer.wide().row(0)[:2]  # doctest: +SKIP
            (0, 0)
            >>> layer.decoded_values().row(0)[:2]  # doctest: +SKIP
            ('By MS/MS', 'By MS/MS')
        """
        return self.semantics.decode(self.wide())

    @classmethod
    def from_wide(
        cls,
        layer_name: str,
        values: pl.DataFrame,
        *,
        role: FinalLayerRole | None = None,
        semantic_roles: tuple[str, ...] = (),
        semantics: FinalLayerSemantics | None = None,
    ) -> FinalLayerTable:
        """Store a matrix with a row per var row and a column per obs row, by position.

        Every cell that does not hold the fill is stored, so ``wide()`` returns this matrix;
        columns of different numeric types share their supertype.

        Args:
            layer_name: The layer's name.
            values: The matrix; its column names become ``labels``.
            role: The structural role; ``None`` means ``MeasurementLayerRole()``. Roles are
                apb2-internal, and the default serves every consumer.
            semantic_roles: Semantic roles such as ``abundance``.
            semantics: How the values read; ``None`` means numbers of type ``number``.
                Semantics are apb2-internal, and the default serves every consumer.

        Returns:
            The layer, holding only the stored cells of ``values``.

        Example:
            >>> import polars as pl
            >>> from apb2.api import FinalLayerTable
            >>> values = pl.DataFrame({"A": [100.0, None], "B": [120.0, 50.0]})
            >>> layer = FinalLayerTable.from_wide(
            ...     "Intensity", values, semantic_roles=("abundance",)
            ... )
            >>> layer.cells.height, layer.wide().equals(values)
            (3, True)
        """
        semantics = semantics or QuantitativeLayerSemantics()
        fill = layer_fill(semantics)
        labels = tuple(values.columns)
        if not labels:
            cells = pl.DataFrame(schema={VAR_POS: pl.UInt32, OBS_POS: pl.UInt32, VALUE: pl.Null})
        else:
            label = "_label"
            unpivoted = values.with_row_index(VAR_POS).unpivot(
                index=VAR_POS, variable_name=label, value_name=VALUE
            )
            position = pl.col(label).replace_strict(
                {name: index for index, name in enumerate(labels)}, return_dtype=pl.UInt32
            )
            value = pl.col(VALUE)
            stored = value.is_not_null() if fill is None else value.is_null() | (value != fill)
            cells = unpivoted.select(VAR_POS, position.alias(OBS_POS), VALUE).filter(stored)
        return cls(
            layer_name,
            cells,
            values.height,
            labels,
            role=role or MeasurementLayerRole(),
            semantic_roles=semantic_roles,
            semantics=semantics,
        )


def layer_fill(semantics: FinalLayerSemantics) -> int | None:
    """What a cell no row names holds: the missing code of a category, else null."""
    return semantics.missing_code if isinstance(semantics, CategoricalLayerSemantics) else None


@dataclass(slots=True)
class ParsedLevel:
    """One parsed quantification level; it introduces no identity of its own.

    Observations, usually runs, are the ``obs`` rows and features the ``var`` rows. Parsing and
    ``read_parsed_levels()`` return levels inside a ``ParsedLevels``; ``build()`` makes one from
    plain Polars frames.

    Attributes:
        obs: The observation axis: its ``frame`` and ``key_columns``.
        var: The variable axis: its ``frame``, ``key_columns`` and ``roles``, which map
            semantic roles such as ``protein_assignment`` to var columns.
        primary_layer_name: The primary layer; h5ad and h5mu writers store it as ``X``.
        uns: The level's parse record, as stored.
        layers: Every layer by name.
        obsm: Frames aligned with the obs rows.
        varm: Frames aligned with the var rows.
        obsp: Pairwise obs frames with ``row``, ``column`` and ``value`` columns.
        varp: Pairwise var frames with ``row``, ``column`` and ``value`` columns.
        metadata: Other producers' records, such as an annotation report.
        export_uns: Keys written as they are into the level's top-level ``uns``; empty for a
            parsed result.

    Example:
        >>> from pathlib import Path
        >>> from apb2.api import read_parsed_levels
        >>> parsed = read_parsed_levels(Path("results/maxquant_astral.h5mu"))  # doctest: +SKIP
        >>> protein = parsed.levels["protein"]  # doctest: +SKIP
        >>> protein.primary_layer_name, list(protein.layers)  # doctest: +SKIP
        ('Intensity', ['Intensity', 'LFQ_intensity', 'iBAQ', 'Identification_type'])
        >>> protein.obs.key_columns, protein.var.roles["protein_assignment"]  # doctest: +SKIP
        (('Raw_file',), 'Protein_IDs')
    """

    obs: ObsFinal
    # ObsFinal(frame=obs_final_frame, key_columns=("sample",))

    var: VarFinal
    # VarFinal(frame=var_final_frame, key_columns=("ProForma_ion",))

    primary_layer_name: str
    # "Intensity"

    uns: dict[str, JsonValue]
    # The parse record, as stored: {"provenance": {"rule_json": "..."}, "result": {...},
    #                               "summary": [{"name": "unreadable_cells", ...}]}

    layers: dict[str, FinalLayerTable]
    # {"Intensity": intensity_final, "QValue": q_value_final}

    obsm: dict[str, pl.DataFrame]
    # {"sample_covariates": pl.DataFrame({"batch": ["A", "B", "A"]})}

    varm: dict[str, pl.DataFrame]
    # {"protein_scores": pl.DataFrame({"score": [0.91, 0.73]})}

    obsp: dict[str, pl.DataFrame]
    # {"sample_graph": pl.DataFrame({"row": [0, 1], "column": [1, 0], "value": [0.8, 0.8]})}

    varp: dict[str, pl.DataFrame]
    # {"similarity": pl.DataFrame({"row": [0], "column": [1], "value": [0.6]})}

    metadata: dict[str, JsonValue] = field(default_factory=dict)
    # Other producers' records: {"prolfquapp": {"result": {"annotation": {...}}, "summary": []}}

    export_uns: dict[str, JsonValue] = field(default_factory=dict)
    # Keys a consumer reads from the top-level uns, empty for a parsed result:
    # {"search_engine": "dia-nn", "acquisition": None}

    @classmethod
    def build(
        cls,
        obs: pl.DataFrame,
        obs_keys: Sequence[str],
        var: pl.DataFrame,
        var_keys: Sequence[str],
        var_roles: Mapping[str, str],
        primary_layer: str,
        abundance: Mapping[str, pl.DataFrame],
        auxiliary: Mapping[str, pl.DataFrame] | None = None,
        uns: Mapping[str, JsonValue] | None = None,
        metadata: Mapping[str, JsonValue] | None = None,
        obsm: Mapping[str, pl.DataFrame] | None = None,
        varm: Mapping[str, pl.DataFrame] | None = None,
        obsp: Mapping[str, pl.DataFrame] | None = None,
        varp: Mapping[str, pl.DataFrame] | None = None,
        export_uns: Mapping[str, JsonValue] | None = None,
    ) -> ParsedLevel:
        """Build a level from plain frames.

        Every layer is one frame with a row per ``var`` row and a column per ``obs`` row, by
        position; its column names are replaced. Abundance layers are measurements carrying the
        ``abundance`` role; auxiliary layers are diagnostics, integer when all their columns are.
        ``export_uns`` is written as it is into the level's top-level ``uns``.

        Args:
            obs: The observation frame, one row per observation.
            obs_keys: The obs columns that identify an observation.
            var: The variable frame, one row per feature.
            var_keys: The var columns that identify a feature.
            var_roles: Semantic roles, such as ``protein_assignment``, mapped to var columns.
            primary_layer: The abundance layer that is the primary layer.
            abundance: Abundance layers by name.
            auxiliary: Diagnostic layers by name, such as counts.
            uns: The level's parse record.
            metadata: Other producers' records.
            obsm: Frames aligned with the obs rows.
            varm: Frames aligned with the var rows.
            obsp: Pairwise obs frames with ``row``, ``column`` and ``value`` columns.
            varp: Pairwise var frames with ``row``, ``column`` and ``value`` columns.
            export_uns: Keys for the level's top-level ``uns``.

        Returns:
            The level, abundance layers first, then auxiliary layers.

        Raises:
            ValueError: A key or role column is absent, a layer's shape does not match the axes,
                a name is both abundance and auxiliary, or ``primary_layer`` is not abundance.

        Example:
            >>> import polars as pl
            >>> from apb2.api import ParsedLevel
            >>> obs = pl.DataFrame({"sample": ["A", "B"]})
            >>> var = pl.DataFrame({"peptide": ["PEPTIDE", "OTHER"], "protein": ["P1", "P2"]})
            >>> intensity = pl.DataFrame({"A": [100.0, None], "B": [120.0, 50.0]})
            >>> counts = pl.DataFrame({"A": [2, 0], "B": [3, 1]})
            >>> level = ParsedLevel.build(
            ...     obs,
            ...     ("sample",),
            ...     var,
            ...     ("peptide",),
            ...     {"protein_assignment": "protein"},
            ...     primary_layer="Intensity",
            ...     abundance={"Intensity": intensity},
            ...     auxiliary={"Count": counts},
            ... )
            >>> list(level.layers), level.layers["Count"].labels
            (['Intensity', 'Count'], ('obs_0', 'obs_1'))
        """
        absent = (
            (set(obs_keys) - set(obs.columns))
            | (set(var_keys) - set(var.columns))
            | (set(var_roles.values()) - set(var.columns))
        )
        if absent:
            raise ValueError(f"axis columns {sorted(absent)} are absent")
        if primary_layer not in abundance:
            raise ValueError(f"primary layer {primary_layer!r} is not an abundance layer")
        labels = observation_labels(obs.height, reserved=var.columns)
        return cls(
            obs=ObsFinal(frame=obs, key_columns=tuple(obs_keys)),
            var=VarFinal(frame=var, key_columns=tuple(var_keys), roles=dict(var_roles)),
            primary_layer_name=primary_layer,
            uns=dict(uns or {}),
            layers=_new_layers(abundance, auxiliary or {}, labels, var.height),
            obsm=dict(obsm or {}),
            varm=dict(varm or {}),
            obsp=dict(obsp or {}),
            varp=dict(varp or {}),
            metadata=dict(metadata or {}),
            export_uns=dict(export_uns or {}),
        )

    def with_layers(
        self,
        abundance: Mapping[str, pl.DataFrame] | None = None,
        auxiliary: Mapping[str, pl.DataFrame] | None = None,
        varm: Mapping[str, pl.DataFrame] | None = None,
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> ParsedLevel:
        """Return a new level with layers and ``varm`` tables added and metadata sections set.

        Layers follow :meth:`build`; ``metadata`` replaces whole top-level sections.

        Args:
            abundance: Abundance layers to add, by name.
            auxiliary: Diagnostic layers to add, by name.
            varm: Frames aligned with the var rows to add, by name.
            metadata: Metadata sections to set, by name.

        Returns:
            The new level; this level is unchanged.

        Raises:
            ValueError: A layer or ``varm`` name already exists, a layer's shape does not
                match the axes, or a name is both abundance and auxiliary.

        Example:
            >>> import polars as pl
            >>> from apb2.api import ParsedLevel
            >>> level = ParsedLevel.build(
            ...     pl.DataFrame({"sample": ["A", "B"]}),
            ...     ("sample",),
            ...     pl.DataFrame({"peptide": ["PEPTIDE"]}),
            ...     ("peptide",),
            ...     {},
            ...     primary_layer="Intensity",
            ...     abundance={"Intensity": pl.DataFrame({"A": [1.0], "B": [2.0]})},
            ... )
            >>> summed = pl.DataFrame({"A": [3.0], "B": [4.0]})
            >>> level = level.with_layers(abundance={"Summed": summed}, metadata={"history": []})
            >>> list(level.layers), level.metadata
            (['Intensity', 'Summed'], {'history': []})
        """
        added_varm = dict(varm or {})
        labels = self.layers[self.primary_layer_name].labels
        added = _new_layers(abundance or {}, auxiliary or {}, labels, self.var.frame.height)
        clashes = (set(added) & set(self.layers)) | (set(added_varm) & set(self.varm))
        if clashes:
            raise ValueError(f"level already has {sorted(clashes)}")
        return replace(
            self,
            uns=dict(self.uns),
            layers={**self.layers, **added},
            obsm=dict(self.obsm),
            varm={**self.varm, **added_varm},
            obsp=dict(self.obsp),
            varp=dict(self.varp),
            metadata={**self.metadata, **(metadata or {})},
            export_uns=dict(self.export_uns),
        )

    def abundance_layers(self, names: Sequence[str] | None = None) -> tuple[str, ...]:
        """Return every abundance layer in authored order, or ``names`` validated as abundance.

        Args:
            names: The layers to validate; ``None`` selects every abundance layer.

        Returns:
            The selected layer names.

        Raises:
            ValueError: Nothing is selected, a name is absent, or a layer is not a measurement
                carrying the ``abundance`` role.

        Example:
            >>> import polars as pl
            >>> from apb2.api import ParsedLevel
            >>> values = pl.DataFrame({"A": [1.0], "B": [2.0]})
            >>> level = ParsedLevel.build(
            ...     pl.DataFrame({"sample": ["A", "B"]}),
            ...     ("sample",),
            ...     pl.DataFrame({"protein": ["P1"]}),
            ...     ("protein",),
            ...     {},
            ...     primary_layer="Intensity",
            ...     abundance={"Intensity": values, "LFQ_intensity": values},
            ...     auxiliary={"Count": pl.DataFrame({"A": [2], "B": [1]})},
            ... )
            >>> level.abundance_layers()
            ('Intensity', 'LFQ_intensity')
            >>> level.abundance_layers(["Count"])
            Traceback (most recent call last):
            ...
            ValueError: layer 'Count' does not carry the abundance role
        """
        selected = (
            tuple(
                name for name, layer in self.layers.items() if "abundance" in layer.semantic_roles
            )
            if names is None
            else tuple(names)
        )
        if not selected:
            raise ValueError("level has no layer carrying the abundance role")
        for name in selected:
            if name not in self.layers:
                raise ValueError(f"level has no layer {name!r}")
            layer = self.layers[name]
            if "abundance" not in layer.semantic_roles or not layer.role.accepts_primary_layer():
                raise ValueError(f"layer {name!r} does not carry the abundance role")
        return selected


def _new_layers(
    abundance: Mapping[str, pl.DataFrame],
    auxiliary: Mapping[str, pl.DataFrame],
    labels: tuple[str, ...],
    rows: int,
) -> dict[str, FinalLayerTable]:
    """Measurement layers with the abundance role, then integer-or-number diagnostics."""
    both = set(abundance) & set(auxiliary)
    if both:
        raise ValueError(f"layers {sorted(both)} are both abundance and auxiliary")
    layers = {
        name: FinalLayerTable.from_wide(
            name, _positional(name, values, labels, rows), semantic_roles=("abundance",)
        )
        for name, values in abundance.items()
    }
    for name, values in auxiliary.items():
        frame = _positional(name, values, labels, rows)
        integer = all(dtype.is_integer() for dtype in frame.dtypes)
        layers[name] = FinalLayerTable.from_wide(
            name,
            frame,
            role=AuxiliaryLayerRole(),
            semantics=QuantitativeLayerSemantics("integer" if integer else "number"),
        )
    return layers


def _positional(
    name: str, values: pl.DataFrame, labels: tuple[str, ...], rows: int
) -> pl.DataFrame:
    """Name a layer's value columns by observation position after checking its shape."""
    if values.shape != (rows, len(labels)):
        raise ValueError(
            f"layer {name!r} has shape {values.shape}; the axes need {(rows, len(labels))}"
        )
    return values.select(pl.nth(index).alias(label) for index, label in enumerate(labels))


@dataclass(slots=True)
class AnnotationTable:
    """A keyed feature table without a quantitative observation matrix."""

    frame: pl.DataFrame
    key_columns: tuple[str, ...]
    metadata: dict[str, JsonValue] = field(default_factory=dict)


@dataclass(slots=True)
class FeatureRelation:
    """Directed links between the features of a result's levels and annotation tables.

    Each row of ``coordinates`` (``source``, ``row``, ``target``, ``column``, ``value``) maps
    feature ``row`` of the level or annotation table ``source`` to feature ``column`` of
    ``target``; one relation may link several pairs of them.
    """

    coordinates: pl.DataFrame
    metadata: dict[str, JsonValue] = field(default_factory=dict)


@dataclass(slots=True)
class ParsedLevels:
    """One or more parsed levels on one shared observation axis.

    Parsing returns one, ``read_parsed_levels()`` reads one and ``write_parsed_levels()``
    writes one. Writers require the levels to share their observation keys, values and order;
    ``observation_groups()`` splits a result whose levels do not.

    Attributes:
        levels: Levels by name; a parsed result lists them from fine to coarse.
        uns: The root parse record. A parsed result records every input file under
            ``provenance.input_files``, adds ``provenance.search_parameters`` when a parameter
            file was read, and ``observation_groups()`` adds ``result`` entries.
        metadata: Post-parse sections persisted beside, never inside, APB's parse provenance.
        annotation_tables: Keyed feature tables without an observation matrix, by name.
        feature_relations: Directed links between the features of levels and annotation
            tables, by name.
        hierarchy: The hierarchy the levels belong to, or ``None``.
        export_uns: Keys written as they are into the file's root ``uns``; empty for a parsed
            result.

    Example:
        >>> import polars as pl
        >>> from apb2.api import ParsedLevel, ParsedLevels
        >>> level = ParsedLevel.build(
        ...     pl.DataFrame({"sample": ["A", "B"]}),
        ...     ("sample",),
        ...     pl.DataFrame({"protein": ["P1"]}),
        ...     ("protein",),
        ...     {},
        ...     primary_layer="Intensity",
        ...     abundance={"Intensity": pl.DataFrame({"A": [1.0], "B": [2.0]})},
        ... )
        >>> parsed = ParsedLevels({"protein": level}, uns={})
        >>> list(parsed.levels), parsed.hierarchy
        (['protein'], None)
    """

    levels: dict[ParsedLevelName, ParsedLevel]
    # {"peptidoform_ion": ion_parsed_level, "protein": protein_parsed_level}

    uns: dict[str, JsonValue]
    # The root parse record: {"provenance": {"input_files": [...]}} always, with
    # "search_parameters" beside "input_files" when a parameter file was read; a root
    # "levels_without_features" list names levels with no features; grouping adds "result".

    metadata: dict[str, JsonValue] = field(default_factory=dict)
    # Post-parse sections persisted beside, never inside, APB's parse provenance.

    annotation_tables: dict[str, AnnotationTable] = field(default_factory=dict)
    # {"protein_group_members": AnnotationTable(...)}

    feature_relations: dict[str, FeatureRelation] = field(default_factory=dict)
    # {"protein_group_membership": FeatureRelation(...)}

    hierarchy: LevelHierarchy | None = None

    export_uns: dict[str, JsonValue] = field(default_factory=dict)
    # Keys a consumer reads from the file's root uns, empty for a parsed result.

    def with_annotation_table(
        self,
        name: str,
        frame: pl.DataFrame,
        key_columns: Sequence[str],
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> ParsedLevels:
        """Return a new result with one keyed feature table added.

        An annotation table describes features, such as the proteins a peptide maps to, and
        has no observation matrix.

        Args:
            name: The table's name; it must not name a level when the result is written.
            frame: The table, one row per feature.
            key_columns: The columns that identify a row.
            metadata: The table's own metadata.

        Returns:
            The new result; this result is unchanged.

        Raises:
            ValueError: The table name exists, or a key column is absent from ``frame``.

        Example:
            >>> import polars as pl
            >>> from apb2.api import ParsedLevel, ParsedLevels
            >>> level = ParsedLevel.build(
            ...     pl.DataFrame({"sample": ["A"]}),
            ...     ("sample",),
            ...     pl.DataFrame({"peptide": ["PEPTIDE"]}),
            ...     ("peptide",),
            ...     {},
            ...     primary_layer="Intensity",
            ...     abundance={"Intensity": pl.DataFrame({"A": [1.0]})},
            ... )
            >>> parsed = ParsedLevels({"peptide": level}, uns={})
            >>> proteins = pl.DataFrame({"protein": ["P1", "P2"]})
            >>> annotated = parsed.with_annotation_table("proteins", proteins, ("protein",))
            >>> list(annotated.annotation_tables), list(parsed.annotation_tables)
            (['proteins'], [])
        """
        if name in self.annotation_tables:
            raise ValueError(f"result already has annotation table {name!r}")
        absent = set(key_columns) - set(frame.columns)
        if absent:
            raise ValueError(f"annotation table {name!r} lacks key columns {sorted(absent)}")
        table = AnnotationTable(
            frame=frame, key_columns=tuple(key_columns), metadata=dict(metadata or {})
        )
        return self._copy({**self.annotation_tables, name: table}, self.feature_relations)

    def with_feature_relation(
        self,
        name: str,
        coordinates: pl.DataFrame,
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> ParsedLevels:
        """Return a new result with one directed relation between features added.

        ``coordinates`` holds ``source``, ``row``, ``target``, ``column`` and ``value``: feature
        ``row`` of the level or annotation table ``source`` maps to feature ``column`` of
        ``target``.

        Args:
            name: The relation's name.
            coordinates: One row per link, with the columns named above; ``row`` and
                ``column`` are zero-based feature positions.
            metadata: The relation's own metadata.

        Returns:
            The new result; this result is unchanged.

        Raises:
            ValueError: The relation name exists, or a source or target is neither a level nor
                an annotation table of this result.

        Example:
            >>> import polars as pl
            >>> from apb2.api import ParsedLevel, ParsedLevels
            >>> level = ParsedLevel.build(
            ...     pl.DataFrame({"sample": ["A"]}),
            ...     ("sample",),
            ...     pl.DataFrame({"peptide": ["PEPTIDE", "OTHER"]}),
            ...     ("peptide",),
            ...     {},
            ...     primary_layer="Intensity",
            ...     abundance={"Intensity": pl.DataFrame({"A": [1.0, 2.0]})},
            ... )
            >>> proteins = pl.DataFrame({"protein": ["P1"]})
            >>> parsed = ParsedLevels({"peptide": level}, uns={}).with_annotation_table(
            ...     "proteins", proteins, ("protein",)
            ... )
            >>> links = pl.DataFrame(
            ...     {
            ...         "source": ["peptide", "peptide"],
            ...         "row": [0, 1],
            ...         "target": ["proteins", "proteins"],
            ...         "column": [0, 0],
            ...         "value": [1.0, 1.0],
            ...     }
            ... )
            >>> list(parsed.with_feature_relation("peptide_protein", links).feature_relations)
            ['peptide_protein']
        """
        if name in self.feature_relations:
            raise ValueError(f"result already has feature relation {name!r}")
        names = pl.concat([coordinates.get_column("source"), coordinates.get_column("target")])
        known = names.is_in([*self.levels, *self.annotation_tables]).fill_null(value=False)
        unknown = sorted(repr(name) for name in names.filter(~known).unique().to_list())
        if unknown:
            raise ValueError(f"result has no level or annotation table {', '.join(unknown)}")
        relation = FeatureRelation(coordinates=coordinates, metadata=dict(metadata or {}))
        return self._copy(self.annotation_tables, {**self.feature_relations, name: relation})

    def observation_groups(self) -> tuple[ParsedLevels, ...]:
        """Return independently writable groups with compatible observation identities.

        Canonical level order determines the preferred observation identity. Different key
        declarations are joined only through complete, non-null, one-to-one metadata; labels
        themselves are never guessed. Observed relationships remain parse provenance in every
        returned result, including when fractionation prevents alignment. Layer columns are
        positional, so relabelling observation keys without changing row order preserves
        every quantitative cell, including missing values.

        Returns:
            One result per group of levels that can share an observation axis; each can be
            written to its own file.

        Raises:
            ValueError: A level has duplicate observation keys.
            TypeError: The root or a level's parse record holds a ``result`` that is not an
                object.

        Example:
            >>> import polars as pl
            >>> from apb2.api import ParsedLevel, ParsedLevels
            >>> intensity = {"Intensity": pl.DataFrame({"a": [1.0], "b": [2.0]})}
            >>> ion = ParsedLevel.build(
            ...     pl.DataFrame({"run": ["r1", "r2"], "experiment": ["A", "B"]}),
            ...     ("run",),
            ...     pl.DataFrame({"ion": ["PEPTIDE/2"]}),
            ...     ("ion",),
            ...     {},
            ...     primary_layer="Intensity",
            ...     abundance=intensity,
            ... )
            >>> protein = ParsedLevel.build(
            ...     pl.DataFrame({"experiment": ["A", "B"]}),
            ...     ("experiment",),
            ...     pl.DataFrame({"protein": ["P1"]}),
            ...     ("protein",),
            ...     {},
            ...     primary_layer="Intensity",
            ...     abundance=intensity,
            ... )
            >>> parsed = ParsedLevels({"peptidoform_ion": ion, "protein": protein}, uns={})
            >>> groups = parsed.observation_groups()
            >>> len(groups), groups[0].levels["protein"].obs.key_columns
            (1, ('run',))
        """
        groups: dict[tuple[str, ...], dict[ParsedLevelName, ParsedLevel]] = {}
        for name, level in self.levels.items():
            if level.obs.frame.select(level.obs.key_columns).is_duplicated().any():
                raise ValueError(f"level {name!r} has duplicate observation keys")
            groups.setdefault(level.obs.key_columns, {})[name] = level
        if len(groups) <= 1:
            return (replace(self, levels=_shared_axis(self.levels)),)
        relationships: list[JsonValue] = []
        for keys, levels in tuple(groups.items()):
            if keys not in groups:
                continue
            for other_keys, other_levels in tuple(groups.items()):
                if keys == other_keys:
                    continue
                mapping = _relationship(levels, keys, other_keys)
                if mapping is None:
                    continue
                aligned = _align(other_levels, mapping, keys, other_keys)
                relationships.append(
                    {
                        "from_keys": list(keys),
                        "to_keys": list(other_keys),
                        "rows": cast("JsonValue", json.loads(mapping.write_json())),
                        "aligned": bool(aligned),
                    }
                )
                if aligned:
                    levels.update(aligned)
                    del groups[other_keys]
        return tuple(
            replace(
                self,
                levels=_shared_axis({name: levels[name] for name in self.levels if name in levels}),
                uns=_with_result(
                    self.uns,
                    {
                        "observation_keys": list(keys),
                        "observation_relationships": json.dumps(relationships),
                    },
                ),
                feature_relations=_relations_between(
                    self.feature_relations, [*levels, *self.annotation_tables]
                ),
            )
            for keys, levels in groups.items()
        )

    def _copy(
        self,
        annotation_tables: dict[str, AnnotationTable],
        feature_relations: dict[str, FeatureRelation],
    ) -> ParsedLevels:
        """A new result sharing level objects, with its own containers."""
        return replace(
            self,
            levels=dict(self.levels),
            uns=dict(self.uns),
            metadata=dict(self.metadata),
            annotation_tables=dict(annotation_tables),
            feature_relations=dict(feature_relations),
            export_uns=dict(self.export_uns),
        )


def _relationship(
    levels: dict[ParsedLevelName, ParsedLevel],
    keys: tuple[str, ...],
    other_keys: tuple[str, ...],
) -> pl.DataFrame | None:
    columns = tuple(dict.fromkeys((*keys, *other_keys)))
    frames = [
        level.obs.frame.select(columns)
        for level in levels.values()
        if set(columns) <= set(level.obs.frame.columns)
    ]
    if not frames or any(frame.schema != frames[0].schema for frame in frames):
        return None
    return pl.concat(frames).unique(maintain_order=True)


def _align(
    levels: dict[ParsedLevelName, ParsedLevel],
    mapping: pl.DataFrame,
    keys: tuple[str, ...],
    other_keys: tuple[str, ...],
) -> dict[ParsedLevelName, ParsedLevel]:
    if (
        mapping.is_empty()
        or any(mapping.null_count().row(0))
        or mapping.select(keys).is_duplicated().any()
        or mapping.select(other_keys).is_duplicated().any()
    ):
        return {}
    aligned: dict[ParsedLevelName, ParsedLevel] = {}
    additions = tuple(key for key in keys if key not in other_keys)
    for name, level in levels.items():
        frame = level.obs.frame
        if any(frame.schema[key] != mapping.schema[key] for key in other_keys):
            return {}
        # Do not overwrite an already authored metadata column with a different value.
        if set(additions) & set(frame.columns):
            return {}
        joined = frame.join(
            mapping, on=other_keys, how="inner", maintain_order="left", validate="m:1"
        )
        if joined.height != frame.height:
            return {}
        aligned[name] = replace(
            level,
            obs=ObsFinal(frame=joined, key_columns=keys),
            uns=_with_result(level.uns, {"observation_keys_original": list(other_keys)}),
        )
    return aligned


def _with_result(
    record: dict[str, JsonValue], values: dict[str, JsonValue]
) -> dict[str, JsonValue]:
    """A copy of one ``parse`` record with values added to its ``result``."""
    result = record.get("result", {})
    if not isinstance(result, dict):
        raise TypeError("the parse record's result is not an object")
    return {**record, "result": {**result, **values}}


def _relations_between(
    relations: dict[str, FeatureRelation], names: list[str]
) -> dict[str, FeatureRelation]:
    """Each relation's links between ``names``; a relation left without links is dropped."""
    result: dict[str, FeatureRelation] = {}
    for name, relation in relations.items():
        kept = relation.coordinates.filter(
            pl.col("source").is_in(names) & pl.col("target").is_in(names)
        )
        if kept.height or relation.coordinates.is_empty():
            result[name] = replace(relation, coordinates=kept)
    return result


def _shared_axis(levels: dict[str, ParsedLevel]) -> dict[str, ParsedLevel]:
    """Align declared observation keys to their ordered union, retaining missing cells."""
    keys = next(iter(levels.values())).obs.key_columns
    spine = pl.concat([level.obs.frame.select(keys) for level in levels.values()]).unique(
        maintain_order=True
    )
    if all(level.obs.frame.select(keys).equals(spine) for level in levels.values()):
        return levels
    result: dict[str, ParsedLevel] = {}
    position = "__apb_observation_position"
    for name, level in levels.items():
        indexed = level.obs.frame.select(keys).with_row_index(position)
        mapping = (
            spine.join(indexed, on=keys, how="left", maintain_order="left")
            .get_column(position)
            .to_list()
        )
        row_mapping = {old: new for new, old in enumerate(mapping) if old is not None}
        moved = pl.Series(
            OBS_POS, [row_mapping[old] for old in range(level.obs.frame.height)], dtype=pl.UInt32
        )
        labels = observation_labels(spine.height, level.var.frame.columns)
        layers = {
            layer_name: replace(
                layer,
                cells=layer.cells.with_columns(moved.gather(layer.cells.get_column(OBS_POS))),
                height=level.var.frame.height,
                labels=labels,
            )
            for layer_name, layer in level.layers.items()
        }
        result[name] = replace(
            level,
            obs=ObsFinal(
                spine.join(level.obs.frame, on=keys, how="left", maintain_order="left"), keys
            ),
            layers=layers,
            obsm={
                slot: spine.join(
                    level.obs.frame.select(keys).hstack(frame),
                    on=keys,
                    how="left",
                    maintain_order="left",
                ).drop(keys)
                for slot, frame in level.obsm.items()
            },
            obsp={
                slot: frame.with_columns(pl.col("row", "column").replace_strict(row_mapping))
                for slot, frame in level.obsp.items()
            },
        )
    return result
