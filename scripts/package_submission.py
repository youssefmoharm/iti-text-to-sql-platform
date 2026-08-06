"""Create a clean submission ZIP while excluding secrets and runtime artifacts."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root=Path(__file__).resolve().parents[1]
output=root/"submission-text-to-sql-platform.zip"
excluded_dirs={"__pycache__",".pytest_cache",".uv-cache","runtime_tmp","runtime_tmp2","runtime_tmp3","submission_tmp","submission_tmp2","self_test_tmp","final_self_test",".python312",".git"}
excluded_names={".env","platform.db","test_platform.db","migration_check.db","final_audit.db",".python-3.12.10-installer.exe",".python-3.12.12-installer.exe","python-install.log",output.name}
with ZipFile(output,"w",ZIP_DEFLATED) as archive:
    for path in sorted(root.rglob("*")):
        rel=path.relative_to(root)
        if path.is_dir() or any(part in excluded_dirs or part.endswith("_tmp") for part in rel.parts) or path.name in excluded_names: continue
        if rel.parts[:2]==("storage","uploads") and path.name!=".gitkeep": continue
        archive.write(path,rel.as_posix())
print(f"Created {output.name}")
