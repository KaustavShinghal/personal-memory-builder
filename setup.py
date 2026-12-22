"""Explicit package contents for the existing standalone source layout."""

from hashlib import file_digest
import gzip
import os
from pathlib import Path
import stat
import tarfile

from setuptools import setup
from setuptools.command.build_py import build_py
from setuptools.command.sdist import sdist


PACKAGE = "personal_memory_builder"
ROOT_MODULES = (
    "adapters", "assemble", "builder", "connections", "enrichment", "evaluate",
    "guided", "intake", "pmb_launch", "profile_build", "review_queue",
)
ENGINE_MODULES = (
    "action_review", "advice_check", "advice_history", "coaching_history",
    "coaching_packet", "decision_index", "decision_journal", "decision_reader",
    "decision_review", "development_profile", "evidence_links",
    "evidence_requirements", "evolution_index", "evolution_profile",
    "experience_followups", "experience_index", "experience_profile", "focus_index",
    "local_semantic", "memory", "memory_corpora", "memory_hybrid",
    "memory_inspection", "memory_mcp", "memory_review", "outcome_history",
    "project_focus", "project_history", "screening", "task_context",
)


class AllowlistedBuild(build_py):
    def find_package_modules(self, package, package_dir):
        names = ROOT_MODULES if package == PACKAGE else ENGINE_MODULES
        modules = [item for item in super().find_package_modules(package, package_dir)
                   if item[1] in names]
        if set(names) != {item[1] for item in modules}:
            raise RuntimeError(f"Incomplete runtime contents for {package}")
        return modules

    def run(self):
        super().run()
        package_root = Path(self.build_lib) / PACKAGE
        manifest = package_root / "SHA256SUMS.txt"
        expected = {Path(name) for name in self.get_outputs(include_bytecode=0)}
        if {p for p in Path(self.build_lib).rglob("*") if p.is_file()} - expected:
            raise RuntimeError("Unexpected files in build output. Use a fresh build directory.")
        contents = []
        for path in sorted(expected):
            if path.is_file() and path != manifest:
                with path.open("rb") as handle:
                    value = file_digest(handle, "sha256").hexdigest()
                contents.append(f"{value}  {path.relative_to(package_root).as_posix()}\n")
        manifest.write_text("".join(contents), encoding="utf-8", newline="\n")

    def get_outputs(self, include_bytecode=1):
        outputs = super().get_outputs(include_bytecode)
        return outputs + [str(Path(self.build_lib) / PACKAGE / "SHA256SUMS.txt")]


class ReproducibleSdist(sdist):
    def make_archive(self, base_name, format, *args, **kwargs):
        result = super().make_archive(base_name, format, *args, **kwargs)
        if format != "gztar":
            return result
        epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "1767225600"))
        archive = Path(result)
        normalized = archive.with_suffix(".normalized")
        try:
            with (tarfile.open(archive, "r:gz") as original,
                  normalized.open("xb") as raw,
                  gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=epoch) as compressed,
                  tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as final):
                for member in sorted(original.getmembers(), key=lambda item: item.name):
                    if not (member.isfile() or member.isdir()):
                        raise RuntimeError("Unexpected non-regular source distribution entry")
                    member.uid = member.gid = 0
                    member.uname = member.gname = ""
                    member.mtime = epoch
                    member.mode = 0o755 if member.isdir() else 0o644
                    final.addfile(member, original.extractfile(member) if member.isfile() else None)
            normalized.replace(archive)
        finally:
            normalized.unlink(missing_ok=True)
        return result


# Refuse linked input paths before any packaging command copies them.
source_root = Path(__file__).resolve().parent
for line in (source_root / "MANIFEST.in").read_text(encoding="utf-8").splitlines():
    if line.startswith("include "):
        for name in line.split()[1:]:
            path = source_root / name
            for item in (path, *path.parents):
                if item == source_root:
                    break
                entry = item.lstat()
                if stat.S_ISLNK(entry.st_mode) or getattr(entry, "st_file_attributes", 0) & 0x400:
                    raise RuntimeError("Linked packaging input. Use a clean direct copy.")

setup(cmdclass={"build_py": AllowlistedBuild, "sdist": ReproducibleSdist})
