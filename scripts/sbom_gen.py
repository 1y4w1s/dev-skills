"""Zero-dependency CycloneDX 1.5 JSON SBOM generator."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import tomllib


def _parse_dep_spec(spec: str) -> tuple[str, str]:
    for sep in ("==", ">=", "<=", "~=", "!=", ">", "<"):
        if sep in spec:
            name, ver = spec.split(sep, 1)
            return name.strip(), f"{sep}{ver.strip()}"
    return spec.strip(), ""


def generate_sbom(root: Path) -> dict[str, Any]:
    root = root.resolve()
    name = root.name
    version = "0.0.0"
    components: list[dict[str, Any]] = []

    py_toml = root / "pyproject.toml"
    if py_toml.is_file():
        data = tomllib.loads(py_toml.read_text(encoding="utf-8"))
        proj = data.get("project", {})
        name = str(proj.get("name", name))
        version = str(proj.get("version", version))
        for raw in proj.get("dependencies", []):
            dep_name, dep_ver = _parse_dep_spec(str(raw))
            if dep_name:
                components.append(
                    {
                        "type": "library",
                        "name": dep_name,
                        "version": dep_ver or "unspecified",
                        "scope": "required",
                        "purl": f"pkg:pypi/{dep_name}",
                    }
                )
        for group, deps in proj.get("optional-dependencies", {}).items():
            for raw in deps:
                dep_name, dep_ver = _parse_dep_spec(str(raw))
                if dep_name:
                    components.append(
                        {
                            "type": "library",
                            "name": dep_name,
                            "version": dep_ver or "unspecified",
                            "scope": "optional",
                            "group": str(group),
                            "purl": f"pkg:pypi/{dep_name}",
                        }
                    )

    pkg_json = root / "package.json"
    if pkg_json.is_file():
        pdata = json.loads(pkg_json.read_text(encoding="utf-8"))
        if not py_toml.is_file():
            name = str(pdata.get("name", name))
            version = str(pdata.get("version", version))
        for sec, scope in (("dependencies", "required"), ("devDependencies", "optional")):
            for dep_name, dep_ver in (pdata.get(sec) or {}).items():
                components.append(
                    {
                        "type": "library",
                        "name": str(dep_name),
                        "version": str(dep_ver),
                        "scope": scope,
                        "purl": f"pkg:npm/{dep_name}",
                    }
                )

    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "component": {"type": "application", "name": name, "version": version},
        },
        "components": components,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate CycloneDX 1.5 JSON SBOM.")
    parser.add_argument("target", type=Path, nargs="?", default=Path("."))
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    sbom = generate_sbom(args.target)
    rendered = json.dumps(sbom, ensure_ascii=False, indent=2) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
