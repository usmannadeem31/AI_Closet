"""Reference labels were inspected before any evaluation output was generated.

These checks evaluate selection and status, not every natural-language claim.
"""
import json
from pathlib import Path

REFERENCES = json.loads((Path(__file__).parent / "reference_products.json").read_text())

def output_shape(case, result):
    envelope = result.get("json") or {}
    output = envelope.get("output")
    if not isinstance(output, dict):
        return False, "CLI did not emit a JSON object on its expected stream"
    status = output.get("status")
    if status == "ok":
        ok = isinstance(output.get("product"), dict) and isinstance(output.get("reason"), str)
    elif status == "not_found":
        ok = "product" in output and isinstance(output.get("reason"), str)
    elif status == "error":
        ok = isinstance(output.get("stage"), str) and isinstance(output.get("error"), str)
    else:
        ok = False
    return ok, "recognized output structure: %r" % status

def catalog_selection(case, result):
    """Domain check: footwear requests must not select socks with 'Sneakers' in the title."""
    output = (result.get("json") or {}).get("output") or {}
    expected = case["expected"]
    if expected.get("no_suitable_footwear") and output.get("status") == "not_found":
        return output.get("product") is None, "no suitable footwear reported"
    if output.get("status") != "ok":
        return False, "expected a recommendation; got %r" % output.get("status")
    product = output.get("product") or {}
    reference = REFERENCES.get(str(product.get("id")))
    if reference is None or product.get("id") not in expected["source_ids"]:
        return False, "selected ID is outside the pre-inspected reference set"
    for field, value in reference.items():
        if product.get(field) != value:
            return False, "output %s differs from the database reference" % field
    if reference["article_type"] not in expected["article_types"]:
        return False, "requested %s; selected category %s" % (expected["article_types"], reference["article_type"])
    request = case["input"]
    for field in ("color", "gender"):
        wanted = request.get(field, "").strip()
        if wanted and reference[field].casefold() != wanted.casefold():
            return False, "selected product violates %s filter" % field
    return True, "selected product matches reference record and required category/filters"

def status_and_execution(case, result):
    envelope = result.get("json") or {}
    output = envelope.get("output") or {}
    expected = case["expected"]
    if output.get("status") != expected["status"]:
        return False, "status=%r; expected %r" % (output.get("status"), expected["status"])
    if expected["status"] == "error" and output.get("stage") != "validation":
        return False, "expected validation error"
    if expected["status"] == "not_found" and output.get("product") is not None:
        return False, "not_found must not contain a product"
    finished = [event for event in envelope.get("trace", []) if event.get("event") == "finish"]
    if len(finished) != 1:
        return False, "missing or ambiguous finish trace"
    stages = finished[0].get("stages", [])
    if stages != expected["stages"]:
        return False, "executed stages=%r; expected %r" % (stages, expected["stages"])
    if envelope.get("pipeline_exit_code") != expected["exit_code"]:
        return False, "incorrect CLI exit code"
    return True, "honest status and expected stages; inference skipped"
