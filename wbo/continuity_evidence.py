"""Recompute exact set cardinalities from pinned WBO source-registry versions."""
from __future__ import annotations
from .continuity_schema import canonical, decimal_value
from .tabular import load_source, filter_text
from .validation_common import fields, text

def verify_table_cardinality(workspace, reference, fact, group):
    fields(reference, required=("kind","source","column","filters"), label="table_cardinality evidence")
    if reference["kind"] != "table_cardinality":
        raise ValueError("Expected table_cardinality evidence")
    source = reference["source"]
    fields(source, required=("source_id","version"), optional=("encoding","delimiter","sheet"), label="registered source")
    filters = reference["filters"]
    if not isinstance(filters,dict):
        raise ValueError("filters must be a mapping")
    if fact["measure"]["type"]!="cardinality" or fact["measure"]["exactness"]!="exact":
        raise ValueError("Only exact cardinality facts can use table_cardinality evidence")
    selection=group["selection"]
    if group["definition_status"]!="confirmed":
        raise ValueError("Set definition must be confirmed")
    if "filters" not in selection or canonical(selection["filters"])!=canonical(filters):
        raise ValueError("Evidence filters must match the registered set selection")
    column=text(reference["column"],"column")
    if column!=selection.get("identity_column",group["entity_grain"]):
        raise ValueError("Identity column must match the set definition")
    loaded=load_source(workspace,"continuity",source)
    if not loaded.get("pinned") or not loaded.get("registry_source_id") or not loaded.get("registry_version"):
        raise ValueError("Numeric evidence requires a registered immutable source version")
    if column not in loaded["headers"] or not set(filters)<=set(loaded["headers"]):
        raise ValueError("Unknown identity or filter column")
    allowed={k:{filter_text(v) for v in (values if isinstance(values,list) else [values])} for k,values in filters.items()}
    rows=[row for row in loaded["rows"] if all(filter_text(row.get(k)) in vals for k,vals in allowed.items())]
    identities=[filter_text(row.get(column)) for row in rows]
    if any(not value for value in identities):
        raise ValueError("Selected rows contain missing identities")
    actual=len(set(identities))
    expected=decimal_value(fact["measure"]["value"])
    if expected!=expected.to_integral_value() or actual!=int(expected):
        raise ValueError(f"Deterministic count_distinct returned {actual}, expected {expected}")
    lineage={"source_id":loaded["registry_source_id"],"version":loaded["registry_version"],
             "table_view":loaded["table_view"],"identity_column":column,"filters":filters,
             "matched_rows":len(rows),"count_distinct":str(actual)}
    return {"provenance_refs":[loaded["registry_source_id"]+"@"+loaded["registry_version"]],"lineage":lineage}
