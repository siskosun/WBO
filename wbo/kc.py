import subprocess,sys
from pathlib import Path
SCRIPTS={"query":"vault_query.py","lint":"vault_lint.py","correct":"vault_correct.py","extract":"extract_source.py"}
def script_path(command):
    if command not in SCRIPTS:raise ValueError(f"Unsupported Knowledge Compiler command: {command}")
    path=Path(__file__).resolve().parents[1]/"vendor"/"knowledge-compiler"/"scripts"/SCRIPTS[command]
    if not path.is_file():raise FileNotFoundError("Knowledge Compiler submodule missing; run git submodule update --init --recursive")
    return path
def run(command,args):
    return subprocess.call([sys.executable,str(script_path(command)),*args])
