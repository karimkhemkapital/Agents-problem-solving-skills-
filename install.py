"""Install a skill or a standalone Hermes adapter into an explicit destination."""

import argparse
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "introspection-180"


def inventory(path):
    return {
        p.relative_to(path): p.read_bytes()
        for p in path.rglob("*")
        if p.is_file()
        and "__pycache__" not in p.parts
        and p.suffix in {".py", ".md", ".json", ".yaml"}
    }


def install(skills_dir=None, hermes_home=None):
    if (skills_dir is None) == (hermes_home is None):
        raise ValueError("Choose one destination")
    pairs = []
    if hermes_home is not None:
        home = Path(hermes_home).expanduser().resolve()
        skills = home / "skills"
        if (home / "plugin-data" / NAME).exists():
            raise ValueError("Existing profile data detected. Use a separate profile.")
        pairs.append((ROOT / "introspection_180", home / "plugins" / NAME))
    else:
        skills = Path(skills_dir).expanduser().resolve()
    matches = (
        [p for p in skills.rglob("SKILL.md") if p.parent.name == NAME] if skills.is_dir() else []
    )
    if any(p.parent != skills / NAME for p in matches):
        raise ValueError("This skill already exists in a category. Use a separate destination.")
    pairs.append((ROOT / "skills" / NAME, skills / NAME))
    pending = []
    for src, dst in pairs:
        files = inventory(src)
        if not files or dst.is_symlink() or dst.parent.is_symlink():
            raise ValueError(f"Unsafe or missing path: {dst}")
        if dst.exists():
            if not dst.is_dir() or inventory(dst) != files:
                raise ValueError(f"Existing installation differs: {dst}. No overwrite.")
            print("Already installed", dst)
        else:
            pending.append((files, dst))
    for files, dst in pending:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
            staged = Path(tmp) / NAME
            for rel, body in files.items():
                path = staged / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
            if dst.exists():
                raise FileExistsError(dst)
            staged.rename(dst)
        print("Installed", dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--skills-dir", type=Path)
    choice.add_argument("--hermes-home", type=Path)
    try:
        install(**vars(parser.parse_args()))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
