"""GitHub diff inspection and Pull Request creation tools (token never exposed to LLM)."""
from __future__ import annotations

import logging
from typing import Any, Dict

from config import settings

logger = logging.getLogger("kubesentinel.github_tools")


def analyze_git_diff(workload: str = "inventory-service") -> Dict[str, Any]:
    """Inspects recent commits affecting a workload via GitHub API (never fabricates diffs)."""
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
            return {"available": True, "mode": "github_api", "commits": summaries}
        except Exception as exc:
            logger.warning("GitHub API diff check failed: %s", exc)
            return {"available": False, "mode": "error", "commits": [], "error": str(exc)}

    return {
        "available": False,
        "mode": "unconfigured",
        "commits": [],
        "error": "GITHUB_TOKEN not set; recent Git commits not fetched.",
    }


def create_github_pr(title: str, body: str, branch: str, file_path: str, new_content: str) -> Dict[str, Any]:
    """Creates a remediation Pull Request in GitHub (or returns dry-run status if token unset)."""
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
            return {"mode": "error", "created": False, "error": str(exc)}

    return {
        "mode": "dry_run",
        "created": False,
        "branch": branch,
        "title": title,
        "file_path": file_path,
        "message": "Set GITHUB_TOKEN and GITHUB_REPO to open live remediation PRs.",
    }
