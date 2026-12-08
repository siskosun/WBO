from pathlib import Path
from runpy import run_path
import shutil

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py

ROOT=Path(__file__).resolve().parent
ignore_platform_metadata = run_path(str(ROOT / "wbo" / "filesystem.py"))["ignore_platform_metadata"]
ignore_bytecode = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")


def ignore_build_files(directory, names):
    return set(ignore_bytecode(directory, names)) | ignore_platform_metadata(directory, names)

ASSETS={
    "skills":ROOT/"skills",
    "templates":ROOT/"templates",
    "examples":ROOT/"examples",
    "vendor/knowledge-compiler/scripts":ROOT/"vendor"/"knowledge-compiler"/"scripts",
    "vendor/knowledge-compiler/LICENSE":ROOT/"vendor"/"knowledge-compiler"/"LICENSE",
}

class build_py(_build_py):
    def run(self):
        super().run()
        package_dir=Path(self.build_lib)/"wbo"
        resource_dir=package_dir/"_resources"
        self._resource_outputs=[]
        for relative,source in ASSETS.items():
            if not source.exists():
                raise RuntimeError(f"Required WBO build asset is missing: {source}")
            target=resource_dir/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            if source.is_dir():
                shutil.copytree(source,target,dirs_exist_ok=True,ignore=ignore_build_files)
                self._resource_outputs.extend(str(p) for p in target.rglob("*") if p.is_file())
            else:
                shutil.copy2(source,target)
                self._resource_outputs.append(str(target))

    def get_outputs(self,include_bytecode=1):
        outputs=super().get_outputs(include_bytecode)
        return outputs+getattr(self,"_resource_outputs",[])

setup(cmdclass={"build_py":build_py})
