"""GitHub diff inspection and Pull Request creation tools (token never exposed to LLM)."""
from __future__ import annotations

import logging
from typing import Any, Dict

from config import settings

logger = logging.getLogger("kubesentinel.github_tools")


def analyze_git_diff(workload: str = "inventory-service") -> Dict[str, Any]:
    """Inspects recent commits affecting a workload via GitHub API or local fallback."""
    if settings.github_token and settings.github_repo and "your-org" not in settings.github_repo:
        try:
            from github import Github

            gh = Github(settings.github_token)
            repo = gh.get_repo(settings.github_repo)
            commits = list(repo.get_commits()[:3])
            summaries = [
                {
                    "sha": c.sha[:8],
                    "message": c.commit.message.splitlines()[0],
                    "author": c.commit.author.name,
                    "files": [f.filename for f in c.files[:5]],
                }
                for c in commits
            ]
            return {"mode": "github_api", "commits": summaries}
        except Exception as exc:
            logger.warning("GitHub API diff check failed: %s", exc)

    return {
        "mode": "simulation",
        "commits": [
            {
                "sha": "e4a91c2b",
                "message": f"chore({workload}): bump image tag and update POSTGRES_HOST config",
                "author": "ci-bot",
                "files": [f"kubernetes/overlays/prod/kustomization.yaml", f"applications/{workload}/Dockerfile"],
                "suspicious_diff": "- POSTGRES_HOST=postgres\n+ POSTGRES_HOST=postgres-bad-host",
            }
        ],
    }


def create_github_pr(title: str, body: str, branch: str, file_path: str, new_content: str) -> Dict[str, Any]:
    """Creates a remediation Pull Request in GitHub (or returns a dry-run PR payload when offline)."""
    if settings.github_token and settings.github_repo and "your-org" not in settings.github_repo:
        try:
            from github import Github

            gh = Github(settings.github_token)
            repo = gh.get_repo(settings.github_repo)
            default_branch = repo.default_branch
            base_ref = repo.get_git_ref(f"heads/{default_branch}")
            repo.create_git_ref(ref=f"refs/heads/{branch}", sha=base_ref.object.sha)
            existing = repo.get_contents(file_path, ref=branch)
            repo.update_file(file_path, title, new_content, existing.sha, branch=branch)
            pr = repo.create_pull(title=title, body=body, head=branch, base=default_branch)
            return {"mode": "github_api", "created": True, "pr_number": pr.number, "url": pr.html_url}
        except Exception as exc:
            logger.warning("GitHub PR creation failed: %s", exc)

    return {
        "mode": "dry_run",
        "created": False,
        "branch": branch,
        "title": title,
        "file_path": file_path,
        "message": "Set GITHUB_TOKEN and GITHUB_REPO to open live remediation PRs.",
    }
