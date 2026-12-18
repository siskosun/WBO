from __future__ import annotations
import argparse,json,sys
from pathlib import Path
from . import __edition__, __version__
from .assets import _tree_hashes,skill_update,detect_skill_targets,export_skills
from .filesystem import is_platform_metadata
from .guide import render_guide
from .ingest import ingest_source,ingest_pending
from .source_registry import load_registry
from .review import list_reviews,resolve_review
from .notes import create_note
from .kc import run as run_kc,script_path,correct_workspace,lint_workspace
from .manifest import scan_sources
from .metrics import load_metrics_catalog
from .plugins import (
    init_plugin,
    install_plugin,
    iter_active_plugins,
    list_plugins,
    pin_plugin_version,
    resolve_workflow_file,
    set_plugin_enabled,
    validate_active_plugin_set,
)
from .runs import (
    anchor_runs, approve_step, finish_run, list_runs, next_run_step, record_action_result,
    record_step, show_run, start_run,
)
from .search import search_workspace
from .validate import validate_workspace
from .report_numeric import validate_report_manifest
from .data_quality import validate_data_quality
from .query_receipt import create_query_receipt
from .report_evidence import validate_report_evidence
from .validation_common import error as validation_error, exit_code as validation_exit_code, result_base
from .workflow import list_workflows,load_workflow
from .workspace import builtin_skills,init_workspace,resolve_workspace
from . import continuity_cli

def _parser():
    parser=argparse.ArgumentParser(prog="wbo",description="Wanba Business OS local workspace tools")
    parser.add_argument("--version",action="version",version=f"WBO {__version__} ({__edition__})")
    commands=parser.add_subparsers(dest="command",required=True)
    item=commands.add_parser("init");item.add_argument("path");item.add_argument("--name");item.add_argument("--obsidian",action="store_true")
    guide = commands.add_parser("guide", help="Show a read-only guide to the current workspace")
    guide.add_argument("-w", "--workspace")
    for name in ("status","scan","validate"):
        commands.add_parser(name).add_argument("-w","--workspace")
    commands.choices["scan"].add_argument("--max-file-mb",type=int,default=100)
    commands.choices["scan"].add_argument("--deep",action="store_true")
    commands.choices["validate"].add_argument("--check-secrets",action="store_true")
    commands.choices["validate"].add_argument("--deep",action="store_true")
    item=commands.add_parser("search");item.add_argument("query");item.add_argument("-w","--workspace");item.add_argument("--top",type=int,default=10);item.add_argument("--scope",choices=("all","wiki","raw","skills","workflows","templates","outputs"),default="all")
    item.add_argument("--view",choices=("current","history","all"),help="Current by default for all planes; scoped searches default to all versions")
    item.add_argument("--source-id")
    item.add_argument("--version")
    item=commands.add_parser("ingest");item.add_argument("source",nargs="?");item.add_argument("-w","--workspace");item.add_argument("--force",action="store_true");item.add_argument("--max-rows",type=int);item.add_argument("--pending",action="store_true");item.add_argument("--historical",action="store_true");item.add_argument("--timeout",type=int,default=300);item.add_argument("--version-of")
    item=commands.add_parser("query");item.add_argument("query");item.add_argument("-w","--workspace");item.add_argument("--limit",type=int,default=10);item.add_argument("--include-raw",action="store_true")
    item=commands.add_parser("lint");item.add_argument("-w","--workspace");item.add_argument("--strict",action="store_true");item.add_argument("--strict-drift",action="store_true")
    data=commands.add_parser("data");ds=data.add_subparsers(dest="data_command",required=True)
    item=ds.add_parser("validate");item.add_argument("manifest");item.add_argument("-w","--workspace");item.add_argument("--require-query-receipts",action="store_true")
    item=ds.add_parser("receipt");item.add_argument("manifest");item.add_argument("-w","--workspace");item.add_argument("--require-pin",action="store_true")
    report=commands.add_parser("report");rp=report.add_subparsers(dest="report_command",required=True)
    item=rp.add_parser("evidence-validate");item.add_argument("manifest");item.add_argument("-w","--workspace")
    item=rp.add_parser("validate");item.add_argument("manifest");item.add_argument("--require-pinned",action="store_true");item.add_argument("-w","--workspace")
    metrics=commands.add_parser("metrics");mt=metrics.add_subparsers(dest="metrics_command",required=True)
    item=mt.add_parser("list");item.add_argument("-w","--workspace")
    item=mt.add_parser("show");item.add_argument("metric_id");item.add_argument("-w","--workspace")
    item=mt.add_parser("validate");item.add_argument("-w","--workspace")
    item=commands.add_parser("correct");item.add_argument("fact");item.add_argument("-w","--workspace");item.add_argument("--stale");item.add_argument("--target");item.add_argument("--replacement");item.add_argument("--apply",action="store_true")
    note=commands.add_parser("note");ns=note.add_subparsers(dest="note_command",required=True)
    item=ns.add_parser("new");item.add_argument("title");item.add_argument("-w","--workspace");item.add_argument("--type",dest="note_type",choices=("source-summary","entity","concept","pattern","method","decision","synthesis"),default="concept");item.add_argument("--source",action="append");item.add_argument("--description");item.add_argument("--tag",action="append",default=[])
    review=commands.add_parser("review");rv=review.add_subparsers(dest="review_command",required=True)
    item=rv.add_parser("list");item.add_argument("-w","--workspace")
    item=rv.add_parser("resolve");item.add_argument("note");item.add_argument("--source-id",required=True);item.add_argument("--disposition",choices=("historical","revised"),required=True);item.add_argument("--actor",required=True);item.add_argument("-w","--workspace")
    skills=commands.add_parser("skills");ss=skills.add_subparsers(dest="skills_command",required=True)
    item=ss.add_parser("list");item.add_argument("-w","--workspace")
    item=ss.add_parser("check");item.add_argument("-w","--workspace")
    item=ss.add_parser("update");item.add_argument("name");item.add_argument("-w","--workspace");item.add_argument("--apply",action="store_true")
    item=ss.add_parser("export");item.add_argument("destination",nargs="?");item.add_argument("-w","--workspace");item.add_argument("--name");item.add_argument("--auto",action="store_true");item.add_argument("--sync",action="store_true");item.add_argument("--apply",action="store_true");item.add_argument("--include-plugins",action="store_true");item.add_argument("--prune-plugins",action="store_true");item.add_argument("--force-takeover",action="store_true")
    ss.add_parser("targets")
    workflows=commands.add_parser("workflows");ws=workflows.add_subparsers(dest="workflows_command",required=True)
    item=ws.add_parser("list");item.add_argument("-w","--workspace")
    item=ws.add_parser("validate");item.add_argument("-w","--workspace")
    plugin=commands.add_parser("plugin");pl=plugin.add_subparsers(dest="plugin_command",required=True)
    item=pl.add_parser("init");item.add_argument("destination");item.add_argument("--id",dest="plugin_id",required=True);item.add_argument("--name");item.add_argument("--layer",choices=("department","baseline"),default="department");item.add_argument("--department")
    item=pl.add_parser("install");item.add_argument("source");item.add_argument("--no-activate",action="store_true");item.add_argument("-w","--workspace")
    item=pl.add_parser("list");item.add_argument("-w","--workspace")
    item=pl.add_parser("check");item.add_argument("-w","--workspace")
    item=pl.add_parser("enable");item.add_argument("plugin_id");item.add_argument("-w","--workspace")
    item=pl.add_parser("disable");item.add_argument("plugin_id");item.add_argument("-w","--workspace")
    item=pl.add_parser("pin");item.add_argument("plugin_id");item.add_argument("--version",dest="plugin_version",required=True);item.add_argument("-w","--workspace")
    runs=commands.add_parser("run");rs=runs.add_subparsers(dest="run_command",required=True)
    item=rs.add_parser("start");item.add_argument("workflow");item.add_argument("-w","--workspace");item.add_argument("-i","--input",action="append",default=[],metavar="KEY=VALUE");item.add_argument("--input-ref",action="append",default=[])
    item=rs.add_parser("step");item.add_argument("run_id");item.add_argument("step_id");item.add_argument("--status",required=True,choices=("started","completed","failed","skipped"));item.add_argument("-w","--workspace");item.add_argument("--summary",default="");item.add_argument("--output-ref",default="")
    item = rs.add_parser("next")
    item.add_argument("run_id")
    item.add_argument("-w", "--workspace")
    item = rs.add_parser("result")
    item.add_argument("run_id")
    item.add_argument("step_id")
    item.add_argument("--attempt", required=True)
    item.add_argument("--status", required=True, choices=("succeeded", "failed"))
    item.add_argument("--summary", default="")
    item.add_argument("--tool-receipt", default="")
    item.add_argument("-w", "--workspace")
    item=rs.add_parser("approve");item.add_argument("run_id");item.add_argument("step_id");item.add_argument("--actor",required=True);item.add_argument("-w","--workspace")
    for command in ("show","resume"):
        item=rs.add_parser(command);item.add_argument("run_id");item.add_argument("-w","--workspace")
    item=rs.add_parser("finish");item.add_argument("run_id");item.add_argument("--status",required=True,choices=("completed","failed","cancelled"));item.add_argument("-w","--workspace");item.add_argument("--summary",default="")
    item=rs.add_parser("list");item.add_argument("-w","--workspace")
    item=rs.add_parser("anchor");item.add_argument("-w","--workspace")
    continuity_cli.add_parser(commands)
    return parser

def _write_utf8(text):
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None:
        sys.stdout.write(text)
        sys.stdout.flush()
    else:
        stream.write(text.encode("utf-8"))
        stream.flush()


def _emit(value):
    payload = json.dumps(value, ensure_ascii=False, indent=2)
    _write_utf8(payload + "\n")
def _compare_skills(builtin,installed):
    result=[]
    builtin_names={p.name for p in builtin.iterdir() if p.is_dir() and (p/"SKILL.md").is_file()}
    installed_names={p.name for p in installed.iterdir() if p.is_dir() and (p/"SKILL.md").is_file()}
    for name in sorted(builtin_names|installed_names):
        source=builtin/name;target=installed/name
        if not source.exists():
            result.append({"name":name,"status":"local_only"});continue
        if not target.exists():
            result.append({"name":name,"status":"missing"});continue
        a=_tree_hashes(source);b=_tree_hashes(target);changed=sorted(path for path in set(a)|set(b) if a.get(path)!=b.get(path))
        result.append({"name":name,"status":"current" if not changed else "modified","changed_files":changed})
    return {"skills":result,"summary":{"current":sum(x["status"]=="current" for x in result),"modified":sum(x["status"]=="modified" for x in result),"missing":sum(x["status"]=="missing" for x in result),"local_only":sum(x["status"]=="local_only" for x in result)}}

def main(argv=None):
    args=_parser().parse_args(argv)
    try:
        if args.command=="init":_emit(init_workspace(Path(args.path),args.name,obsidian=args.obsidian));return 0
        if args.command=="plugin" and args.plugin_command=="init":
            _emit(init_plugin(Path(args.destination),args.plugin_id,name=args.name,layer=args.layer,department=args.department));return 0
        if args.command=="skills" and args.skills_command=="targets":_emit(detect_skill_targets());return 0
        if args.command == "guide":
            workspace = resolve_workspace(args.workspace, allow_unconfigured=True)
            _write_utf8(render_guide(workspace))
            return 0
        if args.command=="continuity" and args.continuity_command=="hook":
            _emit(continuity_cli.run(None,args));return 0
        workspace=resolve_workspace(getattr(args,"workspace",None))
        if args.command=="continuity":
            _emit(continuity_cli.run(workspace,args));return 0
        if args.command=="status":
            manifest=workspace/"manifests"/"sources.json"
            summary=json.loads(manifest.read_text(encoding="utf-8")).get("summary") if manifest.exists() else None
            skill_state=_compare_skills(builtin_skills(),workspace/"skills")
            drift_warnings=[{"path":"skills/"+x["name"],"message":"Built-in Skill differs from this package; run wbo skills check/update and wbo skills export --sync"} for x in skill_state["skills"] if x["status"] in {"modified","missing"}]
            _emit({"warnings":drift_warnings,"workspace":str(workspace),"raw_files":sum(1 for p in (workspace/"raw").rglob("*") if p.is_file() and not is_platform_metadata(p)),"wiki_notes":sum(1 for p in (workspace/"wiki").rglob("*.md") if p.is_file() and not is_platform_metadata(p)),"skills":len(list((workspace/"skills").glob("*/SKILL.md"))),"workflows":sum(1 for pattern in ("*.yaml","*.yml") for p in (workspace/"workflows").glob(pattern) if not is_platform_metadata(p)),"plugins":list_plugins(workspace),"source_manifest":summary,"source_registry":{"sources":len(load_registry(workspace)["sources"]),"versions":sum(len(s["versions"]) for s in load_registry(workspace)["sources"])},"source_reviews":list_reviews(workspace)["summary"]});return 0
        if args.command=="scan":
            if args.max_file_mb<1:raise ValueError("--max-file-mb must be positive")
            _emit(scan_sources(workspace,args.max_file_mb,args.deep));return 0
        if args.command=="ingest":
            if bool(args.source)==bool(args.pending):raise ValueError("Provide one source file or --pending")
            if args.pending and args.version_of:raise ValueError("--version-of applies to one explicit source file, not --pending")
            result=ingest_pending(workspace,args.force,args.max_rows,args.historical,args.timeout) if args.pending else ingest_source(workspace,args.source,args.force,args.max_rows,args.historical,args.timeout,args.version_of)
            _emit(result);return 0
        if args.command=="review":
            _emit(list_reviews(workspace) if args.review_command=="list" else resolve_review(workspace,args.note,args.source_id,args.disposition,args.actor));return 0
        if args.command=="note":
            _emit(create_note(workspace,args.title,args.note_type,args.source,args.description,args.tag));return 0
        if args.command=="search":_emit(search_workspace(workspace,args.query,args.top,args.scope,view=args.view,source_id=args.source_id,version=args.version));return 0
        if args.command=="query":
            command=[args.query,"--vault",str(workspace),"--limit",str(args.limit),"--json"]
            if args.include_raw:command.append("--include-raw")
            script_path("query")
            return run_kc("query",command)
        if args.command=="lint":
            return lint_workspace(workspace,args.strict,args.strict_drift)
        if args.command=="correct":
            code,payload=correct_workspace(workspace,args.fact,args.stale,args.target,args.replacement,args.apply)
            _emit(payload);return code
        if args.command=="data":
            if args.data_command == "receipt":
                result = create_query_receipt(workspace, args.manifest, require_pin=args.require_pin)
            else:
                result = validate_data_quality(workspace, args.manifest, require_query_receipts=args.require_query_receipts)
            _emit(result)
            return validation_exit_code(result)
        if args.command=="report":
            if args.report_command == "evidence-validate":
                result = validate_report_evidence(workspace, args.manifest)
                _emit(result)
                return validation_exit_code(result)
            result=validate_report_manifest(workspace,args.manifest,require_pinned_sources=args.require_pinned);_emit(result);return 0 if result["ok"] else 1
        if args.command=="metrics":
            catalog=load_metrics_catalog(workspace)
            if args.metrics_command=="validate":
                _emit({"ok":catalog["ok"],"count":len(catalog["metrics"]),"errors":catalog["errors"]});return 0 if catalog["ok"] else 1
            if not catalog["ok"]:
                raise ValueError("; ".join(catalog["errors"]))
            if args.metrics_command=="list":
                _emit([catalog["metrics"][k] for k in sorted(catalog["metrics"])]);return 0
            item=catalog["metrics"].get(args.metric_id)
            if item is None:raise ValueError(f"Unknown metric ID: {args.metric_id}")
            _emit(item);return 0
        if args.command=="validate":
            result=validate_workspace(workspace,args.check_secrets,args.deep);_emit(result);return 0 if result["ok"] else 1
        if args.command=="skills":
            if args.skills_command=="list":
                items=[{"name":p.parent.name,"path":p.parent.relative_to(workspace).as_posix(),"plugin":None} for p in sorted((workspace/"skills").glob("*/SKILL.md"))]
                for pid,aver,snap,manifest,_ in iter_active_plugins(workspace):
                    sdir=snap/manifest["exports"]["skills_dir"]
                    if sdir.exists():
                        for p in sorted(sdir.glob("*/SKILL.md")):
                            items.append({"name":f"{pid}:{p.parent.name}","path":f"plugin:{pid}/{p.parent.relative_to(snap).as_posix()}","plugin":f"{pid}@{aver}"})
                _emit(items);return 0
            if args.skills_command=="check":
                _emit(_compare_skills(builtin_skills(),workspace/"skills"));return 0
            if args.skills_command=="update":
                _emit(skill_update(workspace,builtin_skills(),args.name,args.apply));return 0
            if args.auto and args.destination:raise ValueError("Use --auto or an explicit destination, not both.")
            targets=detect_skill_targets() if args.auto else [{"path":args.destination}] if args.destination else []
            if not targets:raise ValueError("No Skills target found. Set WBO_SKILLS_DIR or specify a destination.")
            if args.auto and args.apply and len(targets)>1:raise ValueError("Select one target with WBO_SKILLS_DIR before applying.")
            _emit({"targets":targets,"results":[export_skills(workspace,Path(t["path"]).expanduser(),args.name,args.sync,args.apply,include_plugins=args.include_plugins,prune_plugins=args.prune_plugins,force_takeover=args.force_takeover) for t in targets]});return 0
        if args.command=="workflows":
            items=list_workflows(workspace)
            if args.workflows_command=="list":_emit(items);return 0
            _emit({"ok":all(item["ok"] for item in items),"items":items});return 0 if all(item["ok"] for item in items) else 1
        if args.command=="plugin":
            if args.plugin_command=="install":
                _emit(install_plugin(workspace,args.source,activate=not args.no_activate));return 0
            if args.plugin_command=="list":
                _emit(list_plugins(workspace));return 0
            if args.plugin_command=="check":
                state=validate_active_plugin_set(workspace);_emit(state);return 0 if state["ok"] else 1
            if args.plugin_command=="enable":
                _emit(set_plugin_enabled(workspace,args.plugin_id,True));return 0
            if args.plugin_command=="disable":
                _emit(set_plugin_enabled(workspace,args.plugin_id,False));return 0
            if args.plugin_command=="pin":
                _emit(pin_plugin_version(workspace,args.plugin_id,args.plugin_version));return 0
        if args.command=="run":
            if args.run_command=="start":
                inputs={}
                for value in args.input:
                    key,sep,raw=value.partition("=")
                    if not sep or not key or key in inputs:raise ValueError("Inputs must use unique KEY=VALUE syntax")
                    inputs[key]=raw
                if args.input_ref:
                    wf_file,_,_=resolve_workflow_file(workspace,args.workflow)
                    definitions=load_workflow(wf_file).get("inputs",[])
                    path_inputs=[x["id"] for x in definitions if x.get("type")=="path"]
                    if len(args.input_ref)!=1 or len(path_inputs)!=1 or path_inputs[0] in inputs:raise ValueError("Use -i KEY=VALUE for declared inputs")
                    inputs[path_inputs[0]]=args.input_ref[0]
                result = start_run(workspace, args.workflow, inputs)
                _emit(result)
                return 0
            if args.run_command == "step":
                result = record_step(workspace, args.run_id, args.step_id, args.status, args.summary, args.output_ref)
                _emit(result)
                return 0
            if args.run_command == "next":
                result = next_run_step(workspace, args.run_id)
                _emit(result)
                return 1 if result["state"] == "blocked" else 0
            if args.run_command == "result":
                result = record_action_result(
                    workspace, args.run_id, args.step_id, args.attempt, args.status,
                    args.summary, args.tool_receipt,
                )
                _emit(result)
                return 0 if result["outcome"] == "accepted" else 1
            if args.run_command=="approve":_emit(approve_step(workspace,args.run_id,args.step_id,args.actor));return 0
            if args.run_command in {"show", "resume"}:
                result = show_run(workspace, args.run_id)
                _emit(result)
                return 0
            if args.run_command == "finish":
                result = finish_run(workspace, args.run_id, args.status, args.summary)
                _emit(result)
                return 0
            if args.run_command=="anchor":_emit(anchor_runs(workspace));return 0
            result = list_runs(workspace)
            _emit(result)
            return 0
    except Exception as exc:
        if args.command == "continuity":
            if getattr(args, "continuity_command", None) == "hook":
                message = ("WBO WorkBuddy Hook failed: " + str(exc) + "\n").encode("utf-8", "replace")
                stream = getattr(sys.stderr, "buffer", None)
                if stream is not None:
                    stream.write(message)
                    stream.flush()
                else:
                    sys.stderr.write(message.decode("utf-8"))
                _emit({"continue": True})
                return 0
            _emit({"schema_version":1,"ok":False,"status":"error","errors":[{"code":"CONTINUITY_ERROR","message":str(exc)}],"ledger_revision":None,"result":None});return 2
        if args.command == "data" or (args.command == "report" and args.report_command == "evidence-validate"):
            result = validation_error(result_base(args.manifest), "COMMAND_ERROR", exc)
            _emit(result)
            return 2
        print(f"wbo: {exc}",file=sys.stderr);return 2
    return 2

if __name__=="__main__":raise SystemExit(main())
