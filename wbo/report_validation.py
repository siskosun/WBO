from __future__ import annotations
import ast, csv, json, re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from pathlib import Path
import yaml
from .util import safe_path, sha256_file
from .source_registry import load_registry, lookup_path, verify_version

SHA256=re.compile(r"^[0-9a-f]{64}$")
NUMBER=re.compile(r"(?<![0-9A-Za-z_.])[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![0-9A-Za-z_.])")
BINARY={ast.Add,ast.Sub,ast.Mult,ast.Div,ast.FloorDiv,ast.Mod,ast.Pow}
UNARY={ast.UAdd,ast.USub}

def _decimal(value,label):
    if isinstance(value,bool) or value is None:raise ValueError(label+" is not numeric")
    try:result=Decimal(str(value).replace(",","").strip())
    except (InvalidOperation,ValueError):raise ValueError(label+" is not numeric") from None
    if not result.is_finite():raise ValueError(label+" must be finite")
    return result

def _expression(source,values):
    if not isinstance(source,str) or not source.strip():raise ValueError("expression must be non-empty text")
    try:tree=ast.parse(source,mode="eval")
    except SyntaxError:raise ValueError("expression syntax is invalid") from None
    def visit(node):
        if isinstance(node,ast.Expression):return visit(node.body)
        if isinstance(node,ast.Constant) and isinstance(node.value,(int,float)) and not isinstance(node.value,bool):return Decimal(str(node.value))
        if isinstance(node,ast.Name):
            if node.id not in values:raise ValueError("unknown expression input: "+node.id)
            return values[node.id]
        if isinstance(node,ast.UnaryOp) and type(node.op) in UNARY:
            value=visit(node.operand)
            return value if isinstance(node.op,ast.UAdd) else -value
        if isinstance(node,ast.BinOp) and type(node.op) in BINARY:
            left,right=visit(node.left),visit(node.right)
            if isinstance(node.op,ast.Add):return left+right
            if isinstance(node.op,ast.Sub):return left-right
            if isinstance(node.op,ast.Mult):return left*right
            if isinstance(node.op,ast.Div):return left/right
            if isinstance(node.op,ast.FloorDiv):return left//right
            if isinstance(node.op,ast.Mod):return left%right
            if isinstance(node.op,ast.Pow):
                if right!=right.to_integral_value() or abs(right)>12:raise ValueError("power exponent must be an integer from -12 to 12")
                return left**int(right)
        raise ValueError("unsupported expression element: "+type(node).__name__)
    with localcontext() as context:
        context.prec=28
        return visit(tree)

def _source_value(workspace,source,registry):
    if not isinstance(source,dict):raise ValueError("source must be a mapping")
    relative=source.get("path");digest=source.get("sha256");locator=source.get("locator")
    if not isinstance(relative,str) or not relative:raise ValueError("source.path must be workspace-relative")
    if not isinstance(digest,str) or not SHA256.fullmatch(digest):raise ValueError("source.sha256 must be lowercase SHA-256")
    path=safe_path(workspace,relative)
    if path.is_symlink() or not path.is_file():raise ValueError("source file missing or unsafe: "+relative)
    match=lookup_path(registry,relative)
    if not match:raise ValueError("numeric input is not a registered WBO source: "+relative)
    source_record,version=match
    if relative!=version.get("original_path"):raise ValueError("numeric input must reference the archived original, not an extraction snapshot: "+relative)
    if version.get("sha256")!=digest:raise ValueError("source hash does not match the registered source version: "+relative)
    integrity_errors=verify_version(workspace,version,deep=True)
    if integrity_errors:raise ValueError("; ".join(integrity_errors))
    actual=sha256_file(path)
    if actual!=digest:raise ValueError("source hash mismatch for "+relative)
    if not isinstance(locator,dict):raise ValueError("source.locator must be a mapping")
    suffix=path.suffix.lower()
    if suffix==".csv":
        row,column=locator.get("row"),locator.get("column")
        if not isinstance(row,int) or isinstance(row,bool) or row<1:raise ValueError("CSV row must be a positive 1-based data row")
        if not isinstance(column,str) or not column:raise ValueError("CSV column must name a header")
        with path.open("r",encoding="utf-8-sig",newline="") as handle:
            reader=csv.DictReader(handle)
            if not reader.fieldnames or column not in reader.fieldnames:raise ValueError("CSV column not found: "+str(column))
            for index,record in enumerate(reader,1):
                if index==row:return _decimal(record.get(column),relative+" row "+str(row)+" "+column)
        raise ValueError("CSV data row not found: "+str(row))
    if suffix==".json":
        pointer=locator.get("json_pointer")
        if not isinstance(pointer,str) or (pointer and not pointer.startswith("/")):raise ValueError("JSON pointer must use RFC 6901 syntax")
        value=json.loads(path.read_text(encoding="utf-8"))
        if pointer:
            for token in pointer[1:].split("/"):
                token=token.replace("~1","/").replace("~0","~")
                if isinstance(value,list):
                    try:value=value[int(token)]
                    except (ValueError,IndexError):raise ValueError("JSON pointer not found: "+pointer) from None
                elif isinstance(value,dict) and token in value:value=value[token]
                else:raise ValueError("JSON pointer not found: "+pointer)
        return _decimal(value,relative+" "+(pointer or "/"))
    if suffix in {".xlsx",".xlsm"}:
        sheet,cell=locator.get("sheet"),locator.get("cell")
        if not isinstance(sheet,str) or not isinstance(cell,str):raise ValueError("XLSX locator requires sheet and cell")
        try:from openpyxl import load_workbook
        except ImportError:raise ValueError("XLSX validation requires pip install wanba-business-os[extract]") from None
        workbook=load_workbook(path,read_only=True,data_only=True)
        try:
            if sheet not in workbook.sheetnames:raise ValueError("XLSX sheet not found: "+sheet)
            return _decimal(workbook[sheet][cell].value,relative+" "+sheet+"!"+cell)
        finally:workbook.close()
    raise ValueError("unsupported source format: "+suffix+" (CSV, JSON, XLSX supported)")

def _report_text(path):
    if path.suffix.lower() in {".md",".txt"}:return path.read_text(encoding="utf-8")
    if path.suffix.lower()==".docx":
        try:from docx import Document
        except ImportError:raise ValueError("DOCX validation requires pip install wanba-business-os[extract]") from None
        doc=Document(path);parts=[p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts)
    raise ValueError("unsupported report format: "+path.suffix+" (Markdown, TXT, DOCX supported)")

def validate_report_numbers(workspace,spec_path):
    spec_file=safe_path(workspace,spec_path)
    if spec_file.is_symlink() or not spec_file.is_file():raise ValueError("spec must be an existing workspace file")
    spec=yaml.safe_load(spec_file.read_text(encoding="utf-8"))
    if not isinstance(spec,dict) or spec.get("schema_version")!=1:raise ValueError("spec must be a schema_version: 1 mapping")
    report_ref=spec.get("report")
    if not isinstance(report_ref,str) or not report_ref:raise ValueError("spec.report must be workspace-relative")
    report_path=safe_path(workspace,report_ref)
    if report_path.is_symlink() or not report_path.is_file():raise ValueError("report missing or unsafe: "+report_ref)
    report=_report_text(report_path)
    inputs,checks=spec.get("inputs"),spec.get("checks")
    if not isinstance(inputs,dict) or not isinstance(checks,list) or not checks:raise ValueError("spec requires inputs mapping and non-empty checks list")
    loaded,source_errors={},{}
    registry=load_registry(workspace)
    for name,source in inputs.items():
        if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*",name):
            source_errors[str(name)]="input name must be a simple identifier";continue
        try:loaded[name]=_source_value(workspace,source,registry)
        except Exception as exc:source_errors[name]=str(exc)
    results=[];seen=set()
    for index,check in enumerate(checks,1):
        if not isinstance(check,dict):
            results.append({"id":"check-"+str(index),"ok":False,"errors":["check must be a mapping"]});continue
        ident=check.get("id","check-"+str(index));errors=[]
        if not isinstance(ident,str) or not ident:ident="check-"+str(index);errors.append("check.id must be non-empty text")
        elif ident in seen:errors.append("duplicate check id: "+ident)
        seen.add(ident)
        unit=check.get("unit")
        if not isinstance(unit,str) or not unit.strip():errors.append("unit must be a non-empty explicit unit label")
        expression=check.get("expression")
        names=set(re.findall(r"\b[A-Za-z][A-Za-z0-9_]*\b",expression)) if isinstance(expression,str) else set()
        for name in sorted(names & source_errors.keys()):errors.append("input "+name+": "+source_errors[name])
        values={name:loaded[name] for name in names if name in loaded}
        calculated=None;display=check.get("expected_display")
        if not any(error.startswith("input ") for error in errors):
            try:
                calculated=_expression(expression,values)
                decimals=check.get("decimals",2)
                if not isinstance(decimals,int) or isinstance(decimals,bool) or not 0<=decimals<=12:raise ValueError("decimals must be an integer from 0 to 12")
                rounded=calculated.quantize(Decimal(1).scaleb(-decimals),rounding=ROUND_HALF_UP)
                expected=format(rounded,"."+str(decimals)+"f")
                if display!=expected:errors.append("expected_display mismatch: formula gives "+expected)
            except (ValueError,ArithmeticError,InvalidOperation) as exc:errors.append(str(exc))
        anchor=check.get("report_anchor")
        if not isinstance(anchor,str) or not anchor:errors.append("report_anchor must be exact non-empty text from the report")
        else:
            count=report.count(anchor)
            if count!=1:errors.append("report_anchor must occur exactly once; found "+str(count))
            if isinstance(display,str):
                tokens=[token.replace(",","") for token in re.findall(NUMBER,anchor)]
                if tokens.count(display)!=1:errors.append("report_anchor must contain expected_display exactly once as a numeric token: "+display)
        results.append({"id":ident,"ok":not errors,"calculated":str(calculated) if calculated is not None else None,
                        "expected_display":display,"unit":unit,"report_anchor":anchor,"errors":errors})
    return {"ok":all(item["ok"] for item in results) and not source_errors,"report":report_ref,"spec":str(spec_path),
            "checks":results,"input_errors":source_errors,"check_count":len(results),
            "passed":sum(item["ok"] for item in results),"failed":sum(not item["ok"] for item in results)}
