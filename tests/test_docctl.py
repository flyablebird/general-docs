from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPOSITORY = Path(__file__).resolve().parents[1]
TOOL = REPOSITORY / "scripts/docctl.py"


def run_tool(root: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), "--root", str(root), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


def run_installed(root: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(root / ".docctl/docctl.py"), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
        and ".rumdl_cache" not in path.parts
        and "__pycache__" not in path.parts
    }


class DocctlTest(unittest.TestCase):
    def copy_fixture(self, name: str) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name) / name
        shutil.copytree(REPOSITORY / "fixtures" / name, root)
        return temporary, root

    def init_project(self, profiles: str) -> tuple[tempfile.TemporaryDirectory[str], Path]:
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name) / "project"
        result = subprocess.run(
            [
                sys.executable,
                str(TOOL),
                "init",
                "--target",
                str(root),
                "--profile",
                profiles,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return temporary, root

    def test_rust_and_cpp_fixtures_pass_the_same_check(self) -> None:
        for name in ("rust-project", "cpp-project"):
            with self.subTest(name=name):
                result = run_tool(REPOSITORY / "fixtures" / name, "check")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("2 managed documents", result.stdout)

    def test_verify_is_read_only_except_for_ignored_cache(self) -> None:
        temporary, root = self.copy_fixture("rust-project")
        self.addCleanup(temporary.cleanup)
        before = snapshot(root)
        result = run_tool(root, "verify")
        after = snapshot(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(before, after)

    def test_missing_metadata_is_rejected(self) -> None:
        temporary, root = self.copy_fixture("rust-project")
        self.addCleanup(temporary.cleanup)
        path = root / "docs/architecture/runtime.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace("- Owner: `runtime`\n", ""),
            encoding="utf-8",
        )
        result = run_tool(root, "check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing metadata fields: Owner", result.stderr)

    def test_stale_index_is_rejected_and_generation_is_idempotent(self) -> None:
        temporary, root = self.copy_fixture("rust-project")
        self.addCleanup(temporary.cleanup)
        decision = root / "docs/decisions/ADR-0001-use-a-library-crate.md"
        decision.write_text(
            decision.read_text(encoding="utf-8").replace(
                "# Use A Library Crate", "# Prefer A Library Crate"
            ),
            encoding="utf-8",
        )
        stale = run_tool(root, "check")
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn("generated index is stale", stale.stderr)
        generated = run_tool(root, "index")
        self.assertEqual(generated.returncode, 0, generated.stderr)
        first = (root / "docs/decisions/INDEX.md").read_bytes()
        generated_again = run_tool(root, "index")
        second = (root / "docs/decisions/INDEX.md").read_bytes()
        self.assertEqual(generated_again.returncode, 0, generated_again.stderr)
        self.assertEqual(first, second)

    def test_init_refuses_to_overwrite_existing_configuration(self) -> None:
        temporary, root = self.init_project("core,execution,debt")
        self.addCleanup(temporary.cleanup)
        config = root / "docs-system.toml"
        original = config.read_bytes()
        result = subprocess.run(
            [sys.executable, str(TOOL), "init", "--target", str(root)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(config.read_bytes(), original)
        self.assertTrue((root / ".docctl/docctl.py").is_file())
        self.assertTrue((root / "docs/work/INDEX.md").is_file())
        self.assertTrue((root / "docs/debt/INDEX.md").is_file())

    def test_init_uses_a_self_contained_hidden_bundle(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name) / "project"
        (root / "templates").mkdir(parents=True)
        existing = root / "templates/project-owned.txt"
        existing.write_text("host project\n", encoding="utf-8")
        initialized = subprocess.run(
            [sys.executable, str(TOOL), "init", "--target", str(root), "--profile", "core"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(initialized.returncode, 0, initialized.stderr)
        self.assertEqual(existing.read_text(encoding="utf-8"), "host project\n")
        self.assertTrue((root / ".docctl/manifest.toml").is_file())
        created = run_installed(root, "new", "architecture", "--title", "Parser")
        self.assertEqual(created.returncode, 0, created.stderr)
        checked = run_installed(root, "check")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        verified = run_installed(root, "verify")
        self.assertEqual(verified.returncode, 0, verified.stdout + verified.stderr)

    def test_installed_doctor_detects_bundle_asset_drift(self) -> None:
        temporary, root = self.init_project("core")
        self.addCleanup(temporary.cleanup)
        manifest = root / ".docctl/manifest.toml"
        manifest.write_text(
            manifest.read_text(encoding="utf-8").replace(
                '"templates/work.md"', '"templates/missing.md"'
            ),
            encoding="utf-8",
        )
        result = run_installed(root, "doctor")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("bundle asset is missing", result.stderr)

    def test_init_rolls_back_after_existing_documents_fail_validation(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name) / "project"
        architecture = root / "docs/architecture/bad.md"
        architecture.parent.mkdir(parents=True)
        architecture.write_text("# Existing Project Document\n", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(TOOL), "init", "--target", str(root), "--profile", "core"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("initialization rolled back", result.stderr)
        self.assertFalse((root / "docs-system.toml").exists())
        self.assertFalse((root / ".docctl").exists())
        self.assertEqual(architecture.read_text(encoding="utf-8"), "# Existing Project Document\n")

    def test_completed_work_requires_formalization_and_user_retirement(self) -> None:
        temporary, root = self.init_project("core,execution")
        self.addCleanup(temporary.cleanup)
        created = run_tool(root, "new", "work", "--title", "Implement parser")
        self.assertEqual(created.returncode, 0, created.stderr)
        work = next((root / "docs/work").glob("*.md"))
        content = work.read_text(encoding="utf-8")
        content = content.replace("- Status: `draft`", "- Status: `completed`")
        content = content.replace("- Retirement: `user-decision`", "- Retirement: `automatic`")
        work.write_text(content, encoding="utf-8")
        run_tool(root, "index")
        result = run_tool(root, "check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("completed work must list Formal-Docs", result.stderr)
        self.assertIn("Retirement must be `user-decision`", result.stderr)

    def test_completed_work_requires_a_managed_formal_document(self) -> None:
        temporary, root = self.init_project("core,execution")
        self.addCleanup(temporary.cleanup)
        self.assertEqual(
            run_tool(root, "new", "work", "--title", "Implement parser").returncode,
            0,
        )
        self.assertEqual(
            run_tool(root, "new", "architecture", "--title", "Parser").returncode,
            0,
        )
        work = root / "docs/work/implement-parser.md"
        content = work.read_text(encoding="utf-8")
        content = content.replace("- Status: `draft`", "- Status: `completed`")
        content = content.replace("- Formal-Docs: `none`", "- Formal-Docs: `docs/README.md`")
        work.write_text(content, encoding="utf-8")
        run_tool(root, "index")
        invalid = run_tool(root, "check")
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("Formal-Docs target is not a formal document", invalid.stderr)
        work.write_text(
            work.read_text(encoding="utf-8").replace(
                "Formal-Docs: `docs/README.md`",
                "Formal-Docs: `docs/architecture/parser.md`",
            ),
            encoding="utf-8",
        )
        run_tool(root, "index")
        valid = run_tool(root, "check")
        self.assertEqual(valid.returncode, 0, valid.stderr)

    def test_formal_document_must_not_depend_on_work(self) -> None:
        temporary, root = self.init_project("core,execution")
        self.addCleanup(temporary.cleanup)
        created = run_tool(root, "new", "work", "--title", "Implement parser")
        self.assertEqual(created.returncode, 0, created.stderr)
        architecture = run_tool(root, "new", "architecture", "--title", "Parser")
        self.assertEqual(architecture.returncode, 0, architecture.stderr)
        path = root / "docs/architecture/parser.md"
        path.write_text(
            path.read_text(encoding="utf-8") + "\n[Implementation](../work/implement-parser.md)\n",
            encoding="utf-8",
        )
        result = run_tool(root, "check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("formal document must not depend on work", result.stderr)

    def test_decision_relationships_must_be_bidirectional(self) -> None:
        temporary, root = self.init_project("core")
        self.addCleanup(temporary.cleanup)
        first = run_tool(root, "new", "decision", "--title", "Old choice")
        second = run_tool(root, "new", "decision", "--title", "New choice")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        old = root / "docs/decisions/ADR-0001-old-choice.md"
        new = root / "docs/decisions/ADR-0002-new-choice.md"
        old.write_text(
            old.read_text(encoding="utf-8")
            .replace("- Status: `proposed`", "- Status: `superseded`")
            .replace("- Superseded-By: `none`", "- Superseded-By: `ADR-0002`"),
            encoding="utf-8",
        )
        new.write_text(
            new.read_text(encoding="utf-8")
            .replace("- Status: `proposed`", "- Status: `accepted`")
            .replace("- Supersedes: `none`", "- Supersedes: `ADR-0001`"),
            encoding="utf-8",
        )
        run_tool(root, "index")
        valid = run_tool(root, "check")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        new.write_text(
            new.read_text(encoding="utf-8").replace(
                "- Supersedes: `ADR-0001`", "- Supersedes: `none`"
            ),
            encoding="utf-8",
        )
        run_tool(root, "index")
        invalid = run_tool(root, "check")
        self.assertNotEqual(invalid.returncode, 0)
        self.assertIn("must list ADR-0001 in Supersedes", invalid.stderr)

    def test_advisory_mode_reports_but_does_not_fail(self) -> None:
        temporary, root = self.copy_fixture("cpp-project")
        self.addCleanup(temporary.cleanup)
        config = root / "docs-system.toml"
        config.write_text(
            config.read_text(encoding="utf-8").replace(
                'mode = "enforced"', 'mode = "advisory"'
            ),
            encoding="utf-8",
        )
        architecture = root / "docs/architecture/library.md"
        architecture.write_text(
            architecture.read_text(encoding="utf-8").replace("## Purpose", "## Missing Purpose"),
            encoding="utf-8",
        )
        result = run_tool(root, "check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("warning:", result.stderr)

    def test_audit_without_configuration_is_read_only(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        legacy = root / "docs/project/modules"
        legacy.mkdir(parents=True)
        (legacy / "core.md").write_text("# Core\n", encoding="utf-8")
        before = snapshot(root)
        result = run_tool(root, "audit")
        after = snapshot(root)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, after)
        self.assertIn("docs/project/modules -> docs/architecture", result.stdout)

    def test_broken_local_link_and_fragment_are_rejected(self) -> None:
        temporary, root = self.copy_fixture("rust-project")
        self.addCleanup(temporary.cleanup)
        readme = root / "README.md"
        readme.write_text(
            readme.read_text(encoding="utf-8")
            + "\n[Missing file](missing.md)\n"
            + "[Missing heading](docs/README.md#missing-heading)\n",
            encoding="utf-8",
        )
        result = run_tool(root, "check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("local link target does not exist", result.stderr)
        self.assertIn("heading fragment does not exist", result.stderr)

    def test_four_backtick_fence_does_not_hide_following_links(self) -> None:
        temporary, root = self.copy_fixture("rust-project")
        self.addCleanup(temporary.cleanup)
        readme = root / "README.md"
        readme.write_text(
            readme.read_text(encoding="utf-8")
            + "\n````markdown\n```\n[Ignored](ignored.md)\n````\n"
            + "[Missing](missing-after-fence.md)\n",
            encoding="utf-8",
        )
        result = run_tool(root, "check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing-after-fence.md", result.stderr)
        self.assertNotIn("ignored.md", result.stderr)

    def test_fenced_headings_cannot_satisfy_document_schema(self) -> None:
        temporary, root = self.copy_fixture("rust-project")
        self.addCleanup(temporary.cleanup)
        architecture = root / "docs/architecture/runtime.md"
        architecture.write_text(
            """# Runtime Architecture

- Type: `architecture`
- Status: `current`
- Updated: `2026-07-20`
- Owner: `runtime`

````markdown
## Purpose
not a real section
## Boundaries
not a real section
## Interfaces
not a real section
## Data Flow
not a real section
## Invariants
not a real section
## References
not a real section
````
""",
            encoding="utf-8",
        )
        result = run_tool(root, "check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing required section: Purpose", result.stderr)

    def test_format_paths_cannot_escape_the_repository(self) -> None:
        temporary, root = self.copy_fixture("cpp-project")
        self.addCleanup(temporary.cleanup)
        outside = root.parent / "outside.md"
        outside.write_text("# Outside   \n", encoding="utf-8")
        config = root / "docs-system.toml"
        config.write_text(
            config.read_text(encoding="utf-8").replace(
                'paths = ["README.md", "docs"]', 'paths = ["../outside.md"]'
            ),
            encoding="utf-8",
        )
        before = outside.read_bytes()
        result = run_tool(root, "format")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("format.paths must be a repository-relative path", result.stderr)
        self.assertEqual(outside.read_bytes(), before)

    def test_format_paths_reject_symlinks_outside_the_repository(self) -> None:
        temporary, root = self.copy_fixture("cpp-project")
        self.addCleanup(temporary.cleanup)
        outside = root.parent / "outside"
        outside.mkdir()
        (root / "outside-link").symlink_to(outside, target_is_directory=True)
        config = root / "docs-system.toml"
        config.write_text(
            config.read_text(encoding="utf-8").replace(
                'paths = ["README.md", "docs"]', 'paths = ["outside-link"]'
            ),
            encoding="utf-8",
        )
        result = run_tool(root, "format")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("format.paths resolves outside the repository", result.stderr)

    def test_generated_index_escapes_titles_and_paths(self) -> None:
        temporary, root = self.init_project("core")
        self.addCleanup(temporary.cleanup)
        created = run_tool(root, "new", "decision", "--title", "A | B ] Choice")
        self.assertEqual(created.returncode, 0, created.stderr)
        original = root / "docs/decisions/ADR-0001-a-b-choice.md"
        renamed = root / "docs/decisions/ADR-0001-a choice (final).md"
        original.rename(renamed)
        indexed = run_tool(root, "index")
        self.assertEqual(indexed.returncode, 0, indexed.stderr)
        content = (root / "docs/decisions/INDEX.md").read_text(encoding="utf-8")
        self.assertIn(r"A \| B \] Choice", content)
        self.assertIn("ADR-0001-a%20choice%20%28final%29.md", content)
        checked = run_tool(root, "check")
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_new_status_receives_a_valid_stable_id(self) -> None:
        temporary, root = self.init_project("execution")
        self.addCleanup(temporary.cleanup)
        result = run_tool(root, "new", "status", "--title", "Parser readiness")
        self.assertEqual(result.returncode, 0, result.stderr)
        status = root / "docs/status/parser-readiness.md"
        self.assertIn("- ID: `STATUS-", status.read_text(encoding="utf-8"))
        checked = run_tool(root, "check")
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_doctor_rejects_vendored_tool_version_drift(self) -> None:
        temporary, root = self.copy_fixture("cpp-project")
        self.addCleanup(temporary.cleanup)
        config = root / "docs-system.toml"
        config.write_text(
            config.read_text(encoding="utf-8").replace(
                'tool_version = "0.2.0"', 'tool_version = "9.0.0"'
            ),
            encoding="utf-8",
        )
        result = run_tool(root, "doctor")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("expects docctl 9.0.0", result.stderr)


if __name__ == "__main__":
    unittest.main()
