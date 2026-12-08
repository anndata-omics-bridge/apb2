"""Axis parameters: what one small axis frame selects, computes, and calls its identity.

``AxisColumnSelection`` describes the physical source of one logical column. Computations
are executable objects in the compiler contract, not configuration copies. ``AxisKeyPlan`` says which columns
carry identity, at which of the three stages. ``ModificationMapEntry`` carries identities
already resolved during rule projection; nothing here consults a registry or a Unimod file.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

type AxisLogicalType = Literal["string", "integer", "number", "boolean", "protein_list"]
"""The logical type a declared axis column is coerced to on its small axis frame."""

type FeatureDuplicateMode = Literal["keep_first", "min", "max", "every_row"]
"""How a var column resolves the values a feature's repeated rows give it."""

EVERY_ROW_SUFFIX = "@every_row"
"""Appended to a vendor column's name for the raw var column holding its ``every_row`` list,
so the same vendor column can also resolve another way."""


@dataclass(frozen=True, slots=True)
class FeatureRanking:
    """A var column takes the value of the feature's row whose ``by`` source ranks best."""

    by: str
    """The physical source of the numeric column that ranks a feature's repeated rows."""
    highest: bool


type FeatureDuplicates = FeatureDuplicateMode | FeatureRanking
"""A var column's duplicate resolution: a mode of its own values, or a ranking by another."""

PROTEIN_LIST_ROLES = frozenset({"fasta_accessions", "protein_assignment"})
"""Roles whose column is a protein list, which every APB result writes ``;``-separated."""

type ModificationTokenPosition = Literal[
    "before_residue", "after_residue", "n_term", "c_term", "embedded", "unknown"
]
type UnknownModificationPolicy = Literal["preserve", "drop", "error"]


@dataclass(frozen=True, slots=True)
class AxisColumnSelection:
    """One declared axis column read from one physical source under one logical type."""

    name: str
    source: str
    logical_type: AxisLogicalType
    separator: str | None = None
    duplicates: FeatureDuplicates = "keep_first"
    """On the var axis, how a feature's repeated rows become one value; obs keeps the first."""
    missing_tokens: tuple[str, ...] = ()
    """Text the vendor writes for a missing value; read as missing before the value."""
    version: str | None = None
    """The software versions whose files carry ``source``, a regex; ``None`` for every version.

    Selections of one name, each with a version, read one column the vendor spells
    differently across versions; a source picks the one whose ``source`` it carries.
    """

    @property
    def resolved(self) -> str:
        """The raw var column holding this selection's value once repeated rows resolve."""
        return self.source + EVERY_ROW_SUFFIX if self.duplicates == "every_row" else self.source


# ---------------------------------------------------------------------------- axis identity


@dataclass(frozen=True, slots=True)
class AxisKeyPlan:
    """The three column sets one axis identity passes through.

    ``raw_key_columns`` distinguishes physical rows before any coercion or computation;
    ``key_input_columns`` are the direct logical inputs of the authored key; and
    ``final_key_columns`` is the authored identity that reaches the result.
    """

    raw_key_columns: tuple[str, ...]
    key_input_columns: tuple[str, ...]
    final_key_columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AxisSourcePlan:
    """What one axis takes off the physical table: its raw keys and its payload columns."""

    keys: AxisKeyPlan
    payload_sources: tuple[str, ...]


# ------------------------------------------------------------------------------ modifications


@dataclass(frozen=True, slots=True)
class ModificationMapEntry:
    """One vendor token and the canonical modification identity it resolved to."""

    token: str
    name: str
    accession: str
    target: tuple[str, ...]
    position: str
    mass_delta: float
