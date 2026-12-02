import json
import os
import shutil
import sys
import time
import webbrowser
from pathlib import Path
from subprocess import PIPE, CalledProcessError, DEVNULL
from tempfile import NamedTemporaryFile, TemporaryDirectory

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from chunk_push import (
    ChunkPushPlan,
    delete_staging_branch,
    direct_push_args,
    remove_leftover_staging_branches,
)
from cli import (
    Cli,
    called_process_error_text,
    is_network_error,
    print_network_failure,
)
from constants import (
    BASE_REPO_OWNER,
    GIT_DIR,
    GH_PUSH_MAX_BYTES,
    GH_PUSH_MAX_FILES,
    HOST,
    ICON_ABORT,
    ICON_ERROR,
    ICON_INFO,
    ICON_PROGRESS,
    ICON_PULL_REQUEST,
    ICON_SUCCESS,
    ICON_WARNING,
    DEEPCRAFT,
    MAIN_BRANCH,
    TARGET_HIGHLIGHT_WORDS,
    TARGET_REPOS,
)
from input import Input, confirm
from updater import ensure_latest_version
from metadata import confirm_metadata, finalize_metadata, format_metadata_json
from metadata.card_image import card_image_spec, copy_card_image, place_card_image
from target_prompts import confirm_restricted, saved_card_content, select_content_category_interactively
from pr_comment import _post_review_comment
from metadata.prompts import colour_key_line, confirm_menu, paint_words
from submission_exclusions import (
    build_submission_exclude_pathspecs,
    filter_submission_paths,
)
from target_repo import validate_target_repos_registry
from utils import group_files
from project_layouts import card_directory_name_from_title, on_disk_names_matching
from validation import (
    print_metadata_notices,
    print_metadata_overview,
    validate_loaded_metadata,
    validate_project_structure,
)
from metadata.link_live import custom_link_issues
from metadata.schemas import validate_metadata_schemas


def onerror(func, path, exc_info):
    import stat
    if not os.access(path, os.W_OK):
        os.chmod(path, stat.S_IWUSR)
        func(path)
    else:
        raise


def cleanup_git_scratch(git_dir: Path) -> None:
    """Remove separate-git-dir scratch and any now-empty parent folders up to .git_deepcraft."""
    if git_dir.exists():
        shutil.rmtree(git_dir, onerror=onerror)
    current = git_dir.parent
    while current.name != GIT_DIR:
        if not current.exists() or any(current.iterdir()):
            return
        current.rmdir()
        current = current.parent
    if current.exists() and not any(current.iterdir()):
        current.rmdir()


def cleanup_git_scratch_with_progress(git_dir: Path) -> None:
    """Remove scratch dir, showing a spinner so large cleanups do not look hung."""
    if not git_dir.exists():
        return
    # After multi-chunk pushes the local object store can be huge; deleting it on
    # Windows often takes minutes with no other output — always tell the user.
    try:
        with cli.busy(
            'Cleaning up temporary git workspace '
            '(can take a few minutes after large pushes)',
        ):
            cleanup_git_scratch(git_dir)
    except KeyboardInterrupt:
        print()
        print(f'  {ICON_WARNING} Cleanup interrupted. You can delete this folder manually:')
        print(f'       {git_dir}')
        print(f'  {ICON_INFO} Or delete the whole "{GIT_DIR}" folder next to your project.')
        print()
        raise


def reset_git_scratch(git_dir: Path) -> None:
    """Remove a partial scratch dir so a network retry can clone into a clean tree."""
    if git_dir.exists():
        shutil.rmtree(git_dir, onerror=onerror)
    git_dir.parent.mkdir(parents=True, exist_ok=True)


def offer_network_retry(action: str, exc: BaseException) -> bool:
    """Explain a connectivity failure and ask whether to retry. Return True to retry."""
    if isinstance(exc, CalledProcessError):
        detail = called_process_error_text(exc)
    else:
        detail = str(exc)
    if not is_network_error(detail) and not is_network_error(str(exc)):
        return False
    print_network_failure(action, detail)
    return confirm('Retry connecting to GitHub?')


def should_reset_branch(pr_state: str, branch_name: str) -> bool:
    """Ask whether to replace a merged/closed fork branch with a fresh one from main."""
    print()
    print('=' * 60)
    print(f'  {ICON_WARNING} A previous PR for branch "{branch_name}" is {pr_state.lower()}.')
    print('=' * 60)
    print(f'  {ICON_INFO} Keep the existing fork branch to preserve its history, or')
    print('  reset it to start fresh from the current upstream main branch.')
    print(f'  {ICON_WARNING} Resetting deletes and recreates this branch on your fork.')
    print('=' * 60)
    print()
    return confirm('Start a fresh branch from main?')


def fork(base_repo: str) -> None:
    gh(['repo', 'fork', base_repo, '--default-branch-only'])
    time.sleep(2)  # Wait for repo to be created


def _is_commit_sha(value: str) -> bool:
    return len(value) == 40 and all(c in '0123456789abcdef' for c in value.lower())


def ensure_fork_matches_upstream(user, target_repo) -> None:
    """`gh repo sync --force` can leave the fork ahead of upstream (stale merge commits).

    Compare the fork's and upstream's main SHA and force-reset the fork's ref via the
    GitHub API when they differ, so the project branch is created from a clean base.
    """
    upstream_sha = gh(['api', f'repos/{target_repo.base_repo}/commits/{MAIN_BRANCH}',
                       '--jq', '.sha'], check=False)
    fork_sha = gh(['api', f'repos/{user}/{target_repo.repo_name}/commits/{MAIN_BRANCH}',
                   '--jq', '.sha'], check=False)
    if not _is_commit_sha(upstream_sha) or not _is_commit_sha(fork_sha):
        print()
        print('=' * 60)
        print(f'  {ICON_ERROR} Could not verify that your fork main matches Infineon.')
        print('=' * 60)
        print(f'  {ICON_INFO} Check network access to GitHub and re-run the tool.')
        print('=' * 60)
        print()
        sys.exit(1)
    if upstream_sha == fork_sha:
        return
    cli.progress('Fork still ahead of upstream; resetting fork main to upstream...')
    patch_rc = gh(['api', '-X', 'PATCH',
                   f'repos/{user}/{target_repo.repo_name}/git/refs/heads/{MAIN_BRANCH}',
                   '-f', f'sha={upstream_sha}', '-F', 'force=true'], check=False)
    if patch_rc != 0:
        print()
        print('=' * 60)
        print(f'  {ICON_ERROR} Failed to reset fork main to Infineon main.')
        print('=' * 60)
        print(f'  {ICON_INFO} Re-run the tool, or sync the fork manually on GitHub.')
        print('=' * 60)
        print()
        sys.exit(1)
    fork_sha_after = gh(['api', f'repos/{user}/{target_repo.repo_name}/commits/{MAIN_BRANCH}',
                         '--jq', '.sha'], check=False)
    if fork_sha_after != upstream_sha:
        print()
        print('=' * 60)
        print(f'  {ICON_ERROR} Fork main still does not match Infineon after reset.')
        print('=' * 60)
        print(f'  {ICON_INFO} Re-run the tool, or sync the fork manually on GitHub.')
        print('=' * 60)
        print()
        sys.exit(1)


def print_header(title: str, *, icon: str = '') -> None:
    sep = '=' * 60
    label = f'{icon} {title}' if icon else title
    print(f'\n{sep}')
    print(f'  {label}')
    print(sep)


def _readme_status(target_repo, project_path: Path) -> str:
    found = (project_path / 'README.md').is_file()
    if target_repo.metadata_only or target_repo.push_metadata_only:
        return f'{ICON_SUCCESS} found' if found else f'{ICON_INFO} optional for this target'
    return f'{ICON_SUCCESS} found' if found else f'{ICON_WARNING} missing (required)'


def print_project_summary(
    *,
    target_repo,
    repo_key: str,
    project_path: Path,
    project_name: str,
    metadata_status: str,
    readme_status: str,
    publication=None,
    card_name_from_title: bool = False,
    content_directory: str | None = None,
    bundled_image: str | None = None,
    image_label: str = 'image',
) -> None:
    """Print the target, path, and branch that a submission will use."""
    print(f'  Target        : {paint_words(target_repo.label, TARGET_HIGHLIGHT_WORDS)} ({repo_key})')
    print(f'  Repository    : {target_repo.base_repo}')
    print(f'  Project path  : {project_path}')
    print(f'  Project name  : {project_name}')
    if target_repo.push_metadata_only and card_name_from_title:
        folder = f'{content_directory}/' if content_directory else ''
        print(f'  {ICON_INFO} A new card is saved in a subfolder named from its title.')
        print(f'  Published file: {folder}<card>/metadata.json')
        print(f'  {_pushed_files_note(bundled_image)}')
    elif target_repo.push_metadata_only and publication is not None:
        print(f'  Published file: {publication.repo_subpath}/metadata.json')
        if bundled_image:
            heading = image_label[:1].upper() + image_label[1:]
            print(f'  {heading:<13}: {publication.repo_subpath}/{bundled_image}')
        print(f'  Branch        : {publication.branch_name}')
        print(f'  Pull request  : {publication.pr_title}')
        print(f'  {_pushed_files_note(bundled_image)}')
    elif target_repo.metadata_only:
        print('  Output        : metadata.json only (no pull request)')
    else:
        print(f'  Branch        : {project_name}')
    print(f'  Project layout: {target_repo.project_layout}')
    print(f'  metadata.json : {metadata_status}')
    print(f'  README.md     : {readme_status}')


def project_steps(target_repo) -> tuple[str, ...]:
    """Steps that follow the project question.

    A metadata-only target, such as model-zoo-aurix, stops after the metadata file.
    """
    if target_repo.metadata_only:
        return ('Create/review metadata.json',)
    return ('Create/review metadata.json', 'Create pull request')


def print_next_steps(steps: tuple[str, ...]) -> None:
    """List the steps the user is about to start."""
    print_header('MAIN STEPS', icon=ICON_INFO)
    for number, title in enumerate(steps, start=1):
        print(f'  {number}. {title}')


def print_step_header(steps: tuple[str, ...], number: int) -> None:
    """Mark the start of one step from :func:`project_steps`, in the standard header style."""
    print_header(f'Step {number} of {len(steps)}: {steps[number - 1]}')


def _pushed_files_note(bundled_image: str | None) -> str:
    """What an extra-content push sends. A partner image is included when present."""
    if bundled_image:
        return (
            f'{ICON_INFO} metadata.json and {bundled_image} are pushed. '
            'A local README.md stays on disk.'
        )
    return (
        f'{ICON_INFO} Only metadata.json is pushed. A local README.md stays on disk.'
    )


def confirm_submission(
    target_repo, repo_key: str, project_path: Path, project_name: str, publication=None,
    bundled_image: str | None = None,
    image_label: str = 'image',
) -> None:
    """Show what will be submitted and stop if the user declines.

    Only for targets that push and open a pull request. metadata.json is already
    saved when this runs. Declining leaves that file in place and does not fork,
    push, or open a pull request.
    """
    print_header('Submission summary', icon=ICON_INFO)
    print(f'{ICON_SUCCESS} metadata.json has been saved. Review what will be submitted:')
    print()
    print_project_summary(
        target_repo=target_repo,
        repo_key=repo_key,
        project_path=project_path,
        project_name=project_name,
        metadata_status=f'{ICON_SUCCESS} saved',
        readme_status=_readme_status(target_repo, project_path),
        publication=publication,
        bundled_image=bundled_image,
        image_label=image_label,
    )
    print()
    print('  Saying yes continues with these steps:')
    print('  1. Fork and sync your repository')
    if target_repo.push_metadata_only and bundled_image:
        print(f'  2. Push metadata.json and the {image_label}')
    elif target_repo.push_metadata_only:
        print('  2. Push metadata.json')
    else:
        print('  2. Push this project')
    print('  3. Create the pull request and open it')
    print()
    if not confirm_menu('Proceed with pull request?', yes='Yes', no='Abort'):
        print(f'{ICON_ABORT} Aborted by user.')
        saved = (
            f'metadata.json and {bundled_image} were saved'
            if bundled_image else 'metadata.json was saved'
        )
        print(f'{ICON_INFO} {saved}. Nothing was pushed.')
        sys.exit(0)
    print()


def looks_like_url(value: str) -> bool:
    return isinstance(value, str) and (value.startswith('http://') or value.startswith('https://'))


def _usable_gh_string(value: object) -> str | None:
    """Return a non-empty gh --jq string, or None when missing/failed."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    # jq prints the JSON null literal when the field is absent.
    if not text or text == 'null':
        return None
    return text


def resolve_git_identity(user: str) -> tuple[str, str]:
    """Return ``(name, email)`` for ``git config user.*``.

    GitHub often hides the account email; fall back to the noreply address so
    commits never fail for lack of identity on a clean machine.
    """
    api_name = _usable_gh_string(gh(['api', 'user', '--jq', '.name'], check=False))
    api_email = _usable_gh_string(gh(['api', 'user', '--jq', '.email'], check=False))
    return api_name or user, api_email or f'{user}@users.noreply.github.com'


def wait_for_pull_request_url(
    head_branch: str,
    *,
    timeout_s: int = 300,
    interval_s: int = 10,
) -> str | None:
    """Poll until ``gh pr view`` returns a URL, or until *timeout_s* elapses."""
    deadline = time.time() + timeout_s
    attempt = 0
    while True:
        attempt += 1
        url = _usable_gh_string(
            gh(
                ['pr', 'view', head_branch, '--json', 'url', '--jq', '.url'],
                check=False,
                quiet_stderr=True,
            ),
        )
        if looks_like_url(url or ''):
            if attempt > 1:
                cli.progress_bar(timeout_s, timeout_s, 'Pull request is ready', final=True)
            return url
        remaining = int(deadline - time.time())
        if remaining <= 0:
            if attempt > 1:
                cli.progress_bar(timeout_s, timeout_s, 'Timed out waiting for PR', final=True)
            return None
        elapsed = max(0, timeout_s - remaining)
        cli.progress_bar(
            elapsed,
            timeout_s,
            f'Waiting for GitHub to prepare the PR (attempt {attempt})...',
        )
        wait_for = min(interval_s, max(1, remaining))
        time.sleep(wait_for)


def fork_parent(user: str, target_repo) -> str | None:
    """``owner/name`` of the repository the user's fork was created from, if known."""
    return _usable_gh_string(
        gh(['api', f'repos/{user}/{target_repo.repo_name}', '--jq', '.parent.full_name'],
           check=False),
    )


def fork_has_wrong_parent(parent: str | None, target_repo) -> bool:
    """True when the fork exists but was created from another repository.

    ``gh repo sync`` and pull requests follow the fork's parent, so a fork made
    from an old source (such as a previous private repository) must be replaced.
    An unknown parent is not treated as a mismatch.
    """
    return bool(parent) and parent.lower() != target_repo.base_repo.lower()


def recreate_fork_with_confirmation(
    user: str, target_repo, *, wrong_parent: str | None = None,
) -> None:
    """Delete and re-fork only after an explicit yes — this wipes all fork branches."""
    print()
    print('=' * 60)
    if wrong_parent:
        print(f'  {ICON_WARNING} Your fork {user}/{target_repo.repo_name} was created from')
        print(f'  {wrong_parent}, not from {target_repo.base_repo}.')
    else:
        print(f'  {ICON_WARNING} Could not sync your fork\'s main branch with {target_repo.repo_owner}.')
    print('=' * 60)
    print(f'  {ICON_WARNING} Recreating the fork DELETES the entire repository')
    print(f'  {user}/{target_repo.repo_name} on your account, including every')
    print('  other project branch and unmerged work on that fork.')
    if wrong_parent:
        print(f'  {ICON_INFO} Pull requests from this fork would go to {wrong_parent}.')
        print('  Copy any work you want to keep from this fork before continuing.')
    else:
        print(f'  {ICON_INFO} Prefer fixing network/permissions and re-running if you')
        print('  have other work on this fork.')
    print('=' * 60)
    print()
    if not confirm('Delete and recreate your entire fork?'):
        print(f'{ICON_ABORT} Aborted — fork was not deleted.')
        print(f'  {ICON_INFO} Re-run the tool later, or sync the fork manually on GitHub.')
        sys.exit(0)
    cli.progress('Recreating fork...')
    # Deleting a repository needs the delete_repo scope; this only asks GitHub
    # for it when the token does not have it yet.
    cli.ensure_github_auth(required_scopes=('workflow', 'delete_repo'))
    gh(['repo', 'delete', f'{user}/{target_repo.repo_name}', '--yes'])
    fork(target_repo.base_repo)


def ensure_remote_branch_for_pr(
    *,
    branch_is_new: bool,
    pushed_changes: bool,
    branch_name: str,
) -> bool:
    """Return False when a new local branch was never pushed (PR head would be missing)."""
    if pushed_changes or not branch_is_new:
        return True
    print()
    print('=' * 60)
    print(f'  {ICON_ERROR} Nothing to push, and branch "{branch_name}" is not on your fork yet.')
    print('=' * 60)
    print(f'  {ICON_INFO} A pull request cannot be created until the branch exists')
    print('  on GitHub with at least one commit that differs from main.')
    print(f'  {ICON_INFO} Make sure your project has content to submit, then re-run.')
    print('=' * 60)
    print()
    return False


def stage_paths_with_progress(
    paths: list[str],
    *,
    label: str,
    batch_size: int = 400,
) -> None:
    """``git add`` *paths*, updating a progress bar for large batches."""
    total = len(paths)
    if total == 0:
        return
    if total <= batch_size:
        cli.progress(f'Staging {label} ({total} file{"s" if total != 1 else ""})...')
        with NamedTemporaryFile('w', delete=False) as pathspec:
            pathspec.write('\n'.join(paths))
            pathspec.close()
            git(['add', f'--pathspec-from-file={pathspec.name}'])
            os.remove(pathspec.name)
        return

    cli.progress_bar(0, total, f'Staging {label}...')
    for start in range(0, total, batch_size):
        chunk = paths[start:start + batch_size]
        with NamedTemporaryFile('w', delete=False) as pathspec:
            pathspec.write('\n'.join(chunk))
            pathspec.close()
            git(['add', f'--pathspec-from-file={pathspec.name}'])
            os.remove(pathspec.name)
        done = min(total, start + len(chunk))
        cli.progress_bar(
            done,
            total,
            f'Staging {label}...',
            final=(done >= total),
        )


def _pr_compare_url(head_branch: str, target_repo) -> str:
    """GitHub compare URL to open a PR from *head_branch* into Infineon main."""
    return (
        f'{HOST}/{target_repo.base_repo}/compare/{MAIN_BRANCH}...{head_branch}'
        f'?expand=1'
    )


def _fork_url(user: str, target_repo) -> str:
    return f'{HOST}/{user}/{target_repo.repo_name}'


def _upstream_url(target_repo) -> str:
    return f'{HOST}/{target_repo.base_repo}'


def _print_staging_delete_commands(
    user: str, target_repo, staging_branches: list[str], gh_executable: str,
) -> None:
    """Print the ``gh`` command that deletes each side branch from the fork."""
    print('  To delete it now, run:' if len(staging_branches) == 1 else '  To delete them now, run:')
    for staging_branch in staging_branches:
        print(
            f'      gh api -X DELETE repos/{user}/{target_repo.repo_name}'
            f'/git/refs/heads/{staging_branch}',
        )
    print(f'  {ICON_INFO} If gh is not on your PATH, use {gh_executable} instead of gh.')


def print_staging_branch_left(user: str, target_repo, staging_branch: str, gh_executable: str) -> None:
    """Say that the pull request is updated but its temporary branch is still on the fork."""
    print()
    print('=' * 60)
    print(f'  {ICON_WARNING} The pull request was updated, but the temporary branch')
    print(f'  "{staging_branch}" could not be deleted from your fork.')
    print('=' * 60)
    print(f'  {ICON_INFO} It does no harm. The next run of the tool asks whether to remove it.')
    _print_staging_delete_commands(user, target_repo, [staging_branch], gh_executable)
    print('=' * 60)
    print()


def print_leftover_branches_kept(
    user: str, target_repo, staging_branches: list[str], gh_executable: str,
) -> None:
    """Say that side branches from earlier runs could not be deleted before this run."""
    count = len(staging_branches)
    print()
    print('=' * 60)
    print(
        f'  {ICON_WARNING} Could not delete {count} side branch{"es" if count != 1 else ""}'
        ' left by earlier runs:',
    )
    for staging_branch in staging_branches:
        print(f'      {staging_branch}')
    print('=' * 60)
    print(f'  {ICON_INFO} They do no harm, and this run goes on. A later run tries again.')
    _print_staging_delete_commands(user, target_repo, staging_branches, gh_executable)
    print('=' * 60)
    print()


def ask_about_recent_staging_branches(names: list[str]) -> bool:
    """Ask before deleting side branches younger than a day; True means delete them."""
    print()
    print('=' * 60)
    print(f'  {ICON_WARNING} These side branches are less than 24 hours old:')
    for name in names:
        print(f'      {name}')
    print(f'  {ICON_INFO} They may be left by an earlier run, or belong to a run still going.')
    print('=' * 60)
    question = (
        'Do you want to delete those or not? '
        'Be aware that you might delete branches involved in ongoing processes.'
    )
    if confirm(question):
        return True
    print(f'  {ICON_INFO} Left in place.')
    return False


def _fork_git_url(user: str, target_repo) -> str:
    """HTTPS clone URL of the fork, with the account name included.

    Naming the account in the URL lets Git Credential Manager use that account's
    stored sign-in. Without it, each push may prompt for an account choice when
    several GitHub accounts are signed in. The URL carries no password or token.
    """
    return HOST.replace('://', f'://{user}@', 1) + f'/{user}/{target_repo.repo_name}.git'


def open_url_in_browser(url: str) -> bool:
    """Open *url* in the default browser. Return True if the call appeared to succeed."""
    if not looks_like_url(url):
        return False
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


# Infineon's organization template. The website inserts it only for repositories
# in the Infineon org; ``gh pr create`` and the pulls API do not.
_PR_TEMPLATE_MARKER = '--- DO NOT DELETE ANYTHING ABOVE THIS LINE ---'
_INFINEON_PR_TEMPLATE = """\
By creating this pull request you agree to the terms in CONTRIBUTING.md.
https://github.com/Infineon/.github/blob/master/CONTRIBUTING.md
--- DO NOT DELETE ANYTHING ABOVE THIS LINE ---

CONTRIBUTING.md also tells you what to expect in the PR process.

Description
Provide the information we need to review your PR. What problem does the pull request solve? "Bug fix" is not a good description.

Related Issue
If you opened an issue before creating the PR, point to it here.

Context
What do we need to know about your development environment, tools, target, and so on. Screenshots are always helpful if there is a UI element to this PR.
"""


def pull_request_body() -> str:
    """Return the Infineon pull request template, preferring the copy on GitHub."""
    fetched = _usable_gh_string(
        gh(
            [
                'api',
                'repos/Infineon/.github/contents/pull_request_template.md',
                '-H', 'Accept: application/vnd.github.raw',
            ],
            check=False,
            stdout=PIPE,
            quiet_stderr=True,
        ),
    )
    if fetched and _PR_TEMPLATE_MARKER in fetched:
        return fetched
    return _INFINEON_PR_TEMPLATE


def create_pull_request_via_api(
    head_branch: str,
    project_name: str,
    target_repo,
    body_file: Path,
    content_category=None,
) -> str | None:
    """Create a PR with the REST API (more reliable than ``gh pr create`` for huge diffs)."""
    url = _usable_gh_string(
        gh(
            [
                'api',
                f'repos/{target_repo.base_repo}/pulls',
                '-f', f'title={target_repo.pr_title(project_name, content_category)}',
                '-f', f'head={head_branch}',
                '-f', f'base={MAIN_BRANCH}',
                '-f', f'body=@{body_file}',
                '--jq', '.html_url',
            ],
            check=False,
            quiet_stderr=True,
        ),
    )
    return url if looks_like_url(url or '') else None


def create_pull_request_with_retries(
    head_branch: str,
    project_name: str,
    target_repo,
    *,
    attempts: int = 3,
    delay_s: int = 15,
    content_category=None,
) -> str | None:
    """Create a PR, retrying and falling back to the API when the CLI times out.

    Large multi-chunk pushes often make ``gh pr create`` fail while GitHub is still
    computing the diff; the REST create endpoint usually still works.
    """
    body_file = NamedTemporaryFile(
        'w', encoding='utf-8', newline='\n', suffix='-pr-body.md', delete=False,
    )
    body_path = Path(body_file.name)
    try:
        body_file.write(pull_request_body())
        body_file.close()
        for attempt in range(1, attempts + 1):
            cli.progress(
                f'Creating pull request (attempt {attempt}/{attempts})...',
            )
            create_rc = gh([
                'pr', 'create',
                '--base', MAIN_BRANCH,
                '--head', head_branch,
                '--title', target_repo.pr_title(project_name, content_category),
                '--body-file', str(body_path),
            ], check=False, quiet_stderr=True)
            if create_rc == 0:
                return _usable_gh_string(
                    gh(
                        ['pr', 'view', head_branch, '--json', 'url', '--jq', '.url'],
                        check=False,
                        quiet_stderr=True,
                    ),
                )

            # CLI create often fails on huge file lists; try the lighter REST path.
            cli.progress('CLI create did not succeed; trying GitHub API...')
            api_url = create_pull_request_via_api(
                head_branch, project_name, target_repo, body_path, content_category,
            )
            if looks_like_url(api_url or ''):
                return api_url

            # Maybe the PR appeared anyway (race / partial success).
            existing = _usable_gh_string(
                gh(
                    ['pr', 'view', head_branch, '--json', 'url', '--jq', '.url'],
                    check=False,
                    quiet_stderr=True,
                ),
            )
            if looks_like_url(existing or ''):
                return existing

            if attempt < attempts:
                cli.progress(
                    f'GitHub may still be processing the push; retrying in {delay_s}s...',
                )
                time.sleep(delay_s)
        return None
    finally:
        body_path.unlink(missing_ok=True)


def print_manual_pr_next_steps(user: str, head_branch: str, target_repo) -> None:
    """Tell the user how to finish the PR on GitHub when the tool could not open it."""
    fork_url = _fork_url(user, target_repo)
    upstream_url = _upstream_url(target_repo)
    print(f'  {ICON_INFO} Your project was pushed to your fork. Finish the PR in the browser:')
    print()
    print(f'  1. Open your fork:')
    print(f'       {fork_url}')
    print(f'     or open Infineon\'s repo:')
    print(f'       {upstream_url}')
    print()
    print(f'  2. Near the top of the page, GitHub usually shows a banner about')
    print(f'     recent pushes, with a green "Compare & pull request" button.')
    print(f'     Click that button, review the form, and create the pull request.')
    print()
    print(f'  3. If you do not see the banner yet, wait a minute and refresh')
    print(f'     (large pushes can take a while to appear), or use this link:')
    print(f'       {_pr_compare_url(head_branch, target_repo)}')
    print()
    print(f'  {ICON_INFO} Re-running this tool later is also safe.')


def open_or_create_pull_request(
    head_branch: str,
    project_name: str,
    target_repo,
    metadata: dict | None = None,
    metadata_schema=None,
    content_category=None,
) -> str | None:
    """Create or reuse a PR, poll until a URL is available, then open the browser.

    A newly created PR gets a review comment when *metadata* has values that
    are not in the tool's lists. An existing open PR is left as it is.
    Returns the PR URL on success, or ``None`` when creation/lookup failed.
    Expected ``gh`` misses (no PR yet) do not dump raw CLI help to the user.
    On create failure for large pushes, opens the GitHub compare page so the user
    can finish in the browser without hunting for links.
    """
    print()
    print('=' * 60)
    print(f'  {ICON_INFO} Push to your fork finished.')
    print(f'  {ICON_INFO} Next: create or open the pull request on {target_repo.repo_owner}.')
    print('=' * 60)
    print()

    cli.progress('Checking for an existing open pull request...')
    pr_state = _usable_gh_string(
        gh(
            ['pr', 'view', head_branch, '--json', 'state', '--jq', '.state'],
            check=False,
            quiet_stderr=True,
        ),
    )

    pr_url: str | None = None
    created = False
    if pr_state == 'OPEN':
        cli.progress('Open PR found. Confirming it with GitHub...')
    else:
        cli.progress(
            'No open PR yet. Creating one '
            '(large projects may need a few retries)...',
        )
        # Do not pass --web here: open only after the URL is confirmed ready.
        pr_url = create_pull_request_with_retries(
            head_branch, project_name, target_repo, content_category=content_category,
        )
        created = looks_like_url(pr_url or '')
        if not created:
            compare = _pr_compare_url(head_branch, target_repo)
            print()
            print(f'  {ICON_ERROR} Could not create the pull request automatically.')
            print(f'  {ICON_INFO} Opening the GitHub compare page in your browser...')
            if open_url_in_browser(compare):
                print(f'  {ICON_SUCCESS} Browser opened. Use "Create pull request" on that page.')
            else:
                print(f'  {ICON_WARNING} Could not open the browser automatically.')
                print(f'  {ICON_INFO} Open this link instead:')
                print(f'       {compare}')
            print(f'  {ICON_INFO} Your project may already be on the fork — see next steps below.')
            print()
            return None

    print(f'  {ICON_INFO} Waiting for GitHub to expose the PR (up to ~5 minutes).')
    print(f'  {ICON_WARNING} Stay here — the tool will open the browser when ready.')
    print()
    if not looks_like_url(pr_url or ''):
        pr_url = wait_for_pull_request_url(head_branch)
    if looks_like_url(pr_url or ''):
        if created and metadata is not None and metadata_schema is not None:
            _post_review_comment(gh, cli, head_branch, target_repo, metadata, metadata_schema)
        cli.progress('Opening pull request in browser...')
        if not open_url_in_browser(pr_url):
            gh(['pr', 'view', head_branch, '--web'], check=False, quiet_stderr=True)
        return pr_url

    compare = _pr_compare_url(head_branch, target_repo)
    print()
    print(f'  {ICON_WARNING} Timed out waiting for GitHub to expose the PR URL.')
    print(f'  {ICON_INFO} Opening the compare page in your browser as a fallback...')
    open_url_in_browser(compare)
    print(f'  {ICON_INFO} Your project may already be on the fork — see next steps below.')
    print()
    return None


def card_sparse_checkout_args(repo_subpath: str) -> list[str]:
    """Sparse-checkout patterns that keep one card folder and nothing else."""
    return ['sparse-checkout', 'set', '--no-cone', '!/*', f'/{repo_subpath}/']


def stage_published_card(
    git,
    checkout: Path,
    metadata_path: Path,
    repo_subpath: str,
    image_name: str | None,
) -> list[str]:
    """Copy a card into *checkout* and stage it for the commit the pull request uses.

    ``metadata.json`` is always staged. *image_name*, when set, is the file that
    already sits next to *metadata_path*; it is copied into the same card folder
    and staged with ``git add -f``. The force flag keeps an ignore rule such as
    ``*.webp`` from dropping the image and aborting the metadata commit with it.
    The paths returned are the files in that commit, which is the pull request diff.
    """
    card_dir = checkout / Path(repo_subpath)
    card_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(metadata_path, card_dir / 'metadata.json')
    paths = [f'{repo_subpath}/metadata.json']
    if image_name:
        paths.append(copy_card_image(
            metadata_path.parent, card_dir, image_name, repo_subpath,
        ))
    git(['add', '-f', '--', *paths])
    return paths


def _card_slug_for_new_content(metadata: dict, enabled: bool) -> str:
    """URL-safe folder for a new extra-content card, or empty when not applicable."""
    if not enabled:
        return ''
    title = metadata.get('title')
    if not isinstance(title, str):
        return ''
    return card_directory_name_from_title(title)


# ── Tool start ────────────────────────────────────────────────
validate_target_repos_registry(TARGET_REPOS)
validate_metadata_schemas(TARGET_REPOS)

# Self-update to the latest published version (skipped with --no-update or when
# BASE_REPO_OWNER is overridden for local development).
ensure_latest_version(
    enabled='--no-update' not in sys.argv and BASE_REPO_OWNER == 'Infineon',
)

try:
    args = Input()
except ValueError as exc:
    print(f'{ICON_ERROR} Error: {exc}', file=sys.stderr)
    sys.exit(1)

print_header(f'{DEEPCRAFT} Pull Request Tool', icon=ICON_PULL_REQUEST)

try:
    target_repo = args.target_repo
    project_path = args.project_path
    project_name = args.project_name
    metadata_path = project_path / 'metadata.json'

    saved_card = None
    if target_repo.has_content_categories:
        saved_card = saved_card_content(
            target_repo,
            metadata_path,
            override=args.override_metadata,
        )
        if saved_card is None:
            select_content_category_interactively(args, print_header)
        else:
            category, _loaded = saved_card
            args.select_content_category(category.key)
            print(f'{ICON_INFO} Content type taken from metadata.json: {category.type_label}')
    if not confirm_restricted(
        target_repo,
        before_push=False,
        question='Continue with this restricted repository?',
    ):
        print(f'{ICON_ABORT} Aborted by user.')
        sys.exit(0)

    publication = target_repo.publication(project_name, args.content_category)
    branch_name = publication.branch_name

    # Initial summary
    print_header('Project Summary', icon=ICON_INFO)
    print_project_summary(
        target_repo=target_repo,
        repo_key=args.repo_key,
        project_path=project_path,
        project_name=project_name,
        metadata_status=(
            f'{ICON_SUCCESS} found' if metadata_path.exists()
            else f'{ICON_INFO} not found — will be created'
        ),
        readme_status=_readme_status(target_repo, project_path),
        publication=None if args.card_name_from_title else publication,
        card_name_from_title=args.card_name_from_title,
        content_directory=(
            args.content_category.directory if args.content_category is not None else None
        ),
    )
    print()
    steps = project_steps(target_repo)
    print_next_steps(steps)
    print()
    if not confirm_menu(
        'Proceed with this project and repository?',
        yes='Yes',
        no='Abort',
    ):
        print(f'{ICON_ABORT} Aborted by user.')
        sys.exit(0)
    print()

    # Metadata review / collection (after summary so the user can abort first)
    metadata_schema = args.metadata_schema
    print_step_header(steps, 1)
    print(colour_key_line())
    notices: list[str] = []
    if args.override_metadata or not metadata_path.exists():
        metadata = args.collect_metadata()
    else:
        if saved_card is not None:
            metadata = saved_card[1]
        else:
            try:
                metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f'Could not read existing {metadata_path}: {exc}') from exc
        metadata = validate_loaded_metadata(
            metadata,
            metadata_schema,
            lambda current, field_keys: args.collect_metadata(
                use_cli_args=False,
                previous=current,
                only_fields=field_keys,
            ),
            project_name,
            project_path,
            notices=notices,
            check_links=custom_link_issues,
            collect_all=lambda current: args.collect_metadata(
                use_cli_args=False,
                previous=current,
                review_pass=True,
            ),
        )

    bundled_image = None
    image_label = 'image'
    while metadata:
        metadata = finalize_metadata(metadata, metadata_schema)
        card_slug = _card_slug_for_new_content(metadata, args.card_name_from_title)
        if args.card_name_from_title:
            if not card_slug:
                print(
                    f'{ICON_WARNING} The title does not produce a usable card folder name. '
                    'Use a title that contains letters or digits.',
                )
                metadata = args.collect_metadata(
                    use_cli_args=False, previous=metadata, only_fields={'title'}, review_pass=True,
                )
                continue
            if 'id' in metadata_schema.field_order:
                metadata['id'] = card_slug
        print_metadata_overview(metadata)
        print_metadata_notices(notices)
        folder_note = (
            f'metadata.json will be saved in this folder: {project_path / card_slug}'
            if args.card_name_from_title else None
        )
        answer = confirm_metadata(save_on_yes=True, note=folder_note)
        if answer == 'yes':
            if args.card_name_from_title:
                card_dir = project_path / card_slug
                card_dir.mkdir(parents=True, exist_ok=True)
                metadata_path = card_dir / 'metadata.json'
                project_path = card_dir
                project_name = card_slug
                args.project_name = card_slug
                args.project_path = card_dir
                publication = target_repo.publication(card_slug, args.content_category)
                branch_name = publication.branch_name
            metadata_path.write_text(
                format_metadata_json(metadata),
                encoding='utf-8',
            )
            print(f'{ICON_SUCCESS} Saved {metadata_path}')
            schema_key = (
                args.content_category.schema_key if args.content_category is not None else None
            )
            published_image = place_card_image(metadata_path.parent, metadata, schema_key)
            if published_image is not None:
                bundled_image = published_image.name
                spec = card_image_spec(schema_key)
                if spec is not None:
                    image_label = spec.label
                print(f'{ICON_SUCCESS} Saved {published_image}')
            break
        if answer == 'abort':
            print(f'{ICON_ABORT} Aborted by user.')
            sys.exit(0)
        print(f'{ICON_INFO} Restarting metadata collection... (press Enter to keep previous values)')
        print(f'{ICON_INFO} Auto-filled fields (algorithm, vision sensors/kits, …) can be changed now.')
        args.metadata = args.collect_metadata(
            use_cli_args=False, previous=metadata, review_pass=True,
        )
        metadata = args.metadata

    # metadata_only is a target flag. Any future repo with it set stops here;
    # field contents still come from that repo's schema. Saving metadata.json is
    # the whole job for these targets, so no submission question is asked.
    if target_repo.metadata_only:
        print()
        print(
            f'{ICON_SUCCESS} Wrote {metadata_path}. '
            f'Nothing is pushed to {target_repo.base_repo}.',
        )
        sys.exit(0)

    print_step_header(steps, 2)
    confirm_submission(
        target_repo, args.repo_key, project_path, project_name, publication,
        bundled_image=bundled_image,
        image_label=image_label,
    )
    push_question = 'Push metadata.json and open the pull request?'
    if bundled_image:
        push_question = f'Push metadata.json and the {image_label}, and open the pull request?'
    if not confirm_restricted(
        target_repo,
        before_push=True,
        question=push_question,
    ):
        print(f'{ICON_ABORT} Aborted by user.')
        saved = (
            f'metadata.json and {bundled_image} were saved'
            if bundled_image else 'metadata.json was saved'
        )
        print(f'{ICON_INFO} {saved}. Nothing was pushed.')
        sys.exit(0)

    # Create CLI early so layout checks and GitHub setup can show spinners/progress.
    print()
    print_header('Forking & Syncing Repository', icon=ICON_PROGRESS)
    cli = Cli(verbose=args.verbose, base_repo=target_repo.base_repo)
    cli.progress('Detecting GitHub CLI...')
    gh_label = Path(cli.gh_executable).name if cli.gh_source == 'bundled' else cli.gh_executable
    print(f'  GitHub CLI    : {gh_label} ({cli.gh_source}, {cli.gh_version()})')
    if args.verbose:
        print(f'  {ICON_INFO} Verbose mode  : on (all git/gh commands will be printed)')
    print()

    with cli.busy('Validating project folder layout'):
        validate_project_structure(project_name, project_path, target_repo)
except ValueError as exc:
    print(f'{ICON_ERROR} Error: {exc}', file=sys.stderr)
    sys.exit(1)
except KeyboardInterrupt:
    print()
    print_header('Process Aborted', icon=ICON_ABORT)
    print(f'  {ICON_ABORT} Interrupted by user (Ctrl+C).')
    print()
    sys.exit(130)

cli.progress('Checking git version...')
cli.ensure_git_version()
git = cli.git
gh = cli.gh
# Keep prompts enabled until after auth — login/refresh need the browser flow.
cli.progress('Checking GitHub authentication (may open a browser if needed)...')
cli.ensure_github_auth(required_scopes=('workflow',))
gh(['config', 'set', 'prompt', 'disabled'])
with cli.busy('Loading GitHub user identity'):
    user = gh(['api', 'user', '--jq', '.login'])
    git_name, git_email = resolve_git_identity(user)

# Ensure fork exists and is in-sync with the source repo
with cli.busy('Checking whether your fork exists'):
    fork_exists = bool(
        _usable_gh_string(
            gh(
                ['repo', 'view', f'{user}/{target_repo.repo_name}', '--json', 'name', '--jq', '.name'],
                check=False,
            ),
        ),
    )
if not fork_exists:
    with cli.busy('Creating fork on GitHub'):
        fork(target_repo.base_repo)
else:
    with cli.busy('Checking which repository your fork was created from'):
        existing_parent = fork_parent(user, target_repo)
    if fork_has_wrong_parent(existing_parent, target_repo):
        recreate_fork_with_confirmation(user, target_repo, wrong_parent=existing_parent)
    else:
        with cli.busy(f'Syncing your fork main branch with {target_repo.repo_owner}'):
            sync_ok = gh(
                ['repo', 'sync', f'{user}/{target_repo.repo_name}', '--force', '--branch', MAIN_BRANCH],
                check=False,
            ) == 0
        if not sync_ok:
            recreate_fork_with_confirmation(user, target_repo)
        else:
            ensure_fork_matches_upstream(user, target_repo)

cli.git_dir = git_dir = project_path.parent / GIT_DIR / target_repo.key / project_name
tool_exit_code = 0
# Side branches this run made on the fork. A network retry starts over from a new
# clone and removes the ones its failed attempts left behind.
own_staging_branches: list[str] = []
try:  # Always remove git_dir after this block
    while True:
        reset_git_scratch(git_dir)
        try:
            # Initialize local git
            with TemporaryDirectory() as tmpdir:
                cli.cwd = tmpdir
                branch_was_reset = False
                # Clone empty and shallow. --no-single-branch keeps other branch tips fetchable;
                # --filter=blob:none makes it a partial clone so file contents of unrelated
                # projects are never downloaded (only fetched lazily for the sparse path we use),
                # keeping disk/network usage small even when the fork holds many large projects.
                with cli.busy('Cloning your fork (partial clone; large forks take a while)'):
                    git(['clone', '--no-checkout', '--depth', '1', '--no-single-branch', '--filter=blob:none',
                         f'--separate-git-dir={git_dir}',
                         _fork_git_url(user, target_repo), tmpdir])
                cli.progress('Configuring local git and sparse checkout...')
                git(['remote', 'add', '-t', MAIN_BRANCH, 'upstream', target_repo.base_repo_url])
                git(['config', 'advice.updateSparsePath', 'false'])
                git(['config', 'core.safecrlf', 'false'])
                git(['config', 'user.name', git_name])
                git(['config', 'user.email', git_email])
                git(['config', 'gc.auto', '0'])
                git(['config', 'maintenance.auto', 'false'])

                # Prevent git from processing tracked files that are outside the project
                git(card_sparse_checkout_args(publication.repo_subpath))

                # Switch to the project branch
                branch_ref = f'refs/heads/{branch_name}'
                head_branch = f'{user}:{branch_name}'
                with cli.busy(f'Checking whether branch "{branch_name}" exists on your fork'):
                    # Discard stdout: without this, ls-remote prints the matching ref tip.
                    # Must not use PIPE here — that would return text instead of the exit code.
                    branch_is_new = git(
                        ['ls-remote', '--exit-code', '--quiet', 'origin', branch_ref],
                        check=False,
                        stdout=DEVNULL,
                    ) == 2
                pr_state = None
                if not branch_is_new:
                    cli.progress('Checking pull-request state for this branch...')
                    pr_state = _usable_gh_string(
                        gh(
                            ['pr', 'view', head_branch, '--json', 'state', '--jq', '.state'],
                            check=False,
                            quiet_stderr=True,
                        ),
                    )
                    if pr_state in ('CLOSED', 'MERGED') and should_reset_branch(pr_state, branch_name):
                        cli.progress(f'Resetting fork branch "{branch_name}" to upstream main...')
                        gh(['api', '-X', 'DELETE',
                            f'repos/{user}/{target_repo.repo_name}/git/refs/heads/{branch_name}'], check=False)
                        branch_is_new = True
                        branch_was_reset = True
                if branch_is_new:
                    with cli.busy(f'Creating local branch "{branch_name}" from main'):
                        git(['switch', '-c', branch_name, MAIN_BRANCH])
                else:
                    with cli.busy(
                        f'Switching to branch "{branch_name}" '
                        '(large projects can take several minutes)',
                    ):
                        git(['switch', branch_name])
                commits_ahead = int(git(['rev-list', '--count', branch_ref, f'^refs/heads/{MAIN_BRANCH}'], stdout=PIPE))
                commit_verb = 'Add' if commits_ahead <= 0 else 'Modify'
                metadata_pushed = False
                if target_repo.push_metadata_only:
                    stage_published_card(
                        git,
                        Path(tmpdir),
                        metadata_path,
                        publication.repo_subpath,
                        bundled_image,
                    )
                    staged = git(['diff', '--cached', '--name-only'], stdout=PIPE).strip()
                    if staged:
                        published = ' and '.join(staged.splitlines())
                        cli.progress(f'Committing {published}...')
                        git(['commit', '--quiet', '--no-verify', '-m', f'{commit_verb} {published}'])
                        cli.progress(f'Pushing {published} to GitHub...')
                        git(direct_push_args(force_with_lease=branch_was_reset))
                        metadata_pushed = True

            # The scratch clone above was deleted with its TemporaryDirectory. Later gh
            # calls must not start in that folder, or Windows cannot launch them.
            cli.cwd = project_path.parent

            # Print execution summary
            print_header('Creating / Updating Pull Request', icon=ICON_PROGRESS)
            print(f'  GitHub user   : {user}')
            print(f'  Fork          : {user}/{target_repo.repo_name}')
            print(f'  Branch        : {branch_name} ({"new" if branch_is_new else "existing"})')
            print(f'  Mode          : {commit_verb} files')
            print()

            # Push project content to the user's remote (origin)
            if target_repo.push_metadata_only:
                pushed_changes = metadata_pushed
                if not metadata_pushed:
                    print('\n' + '=' * 60)
                    print(f'  {ICON_INFO} No changes detected — nothing to push.')
                    print('=' * 60 + '\n')
            else:
                cli.cwd = repo_root = project_path.parent
                cli.work_tree = repo_root
                # Handle deletions
                # Use on-disk spellings so a mis-cased Models/ (e.g. models/) is still
                # excluded from the push if validation were ever skipped.
                cli.progress('Preparing ignore rules for Models / local artefacts...')
                ignored_dirs = on_disk_names_matching(project_path, target_repo.git_ignored_dirs)
                ignore_paths = [f':^{project_path.name}/{dir}' for dir in ignored_dirs]
                with cli.busy('Scanning project for local git/Python artefacts to exclude'):
                    ignore_paths.extend(build_submission_exclude_pathspecs(project_path))
                with cli.busy('Checking for deleted files'):
                    diff_names_deleted = filter_submission_paths(
                        git(
                            [
                                'diff', '--name-only', '--diff-filter=D', '--relative', '--',
                                str(project_path), *ignore_paths,
                            ],
                            stdout=PIPE,
                        ),
                        project_path,
                    )
                if diff_names_deleted:
                    cli.progress('Staging deletions...')
                    with NamedTemporaryFile('w', delete=False) as pathspec:
                        pathspec.write(diff_names_deleted)
                        pathspec.close()
                        git(['rm', f'--pathspec-from-file={pathspec.name}'])
                        os.remove(pathspec.name)
                # Divide push into batches under GitHub size and file-count limits.
                # Prefer diff + ls-files over a full-tree intent-to-add: listing 10k+
                # untracked files that way is much faster and still finds every change.
                with cli.busy('Listing changed files (git diff)'):
                    changed_names = filter_submission_paths(
                        git(
                            ['diff', '--name-only', '--relative', '--', str(project_path), *ignore_paths],
                            stdout=PIPE,
                        ),
                        project_path,
                    )
                with cli.busy('Listing new untracked files (can be slow on large folders)'):
                    untracked_names = filter_submission_paths(
                        git(
                            [
                                'ls-files', '--others', '--exclude-standard', '--',
                                str(project_path), *ignore_paths,
                            ],
                            stdout=PIPE,
                        ),
                        project_path,
                    )
                seen: set[str] = set()
                names: list[str] = []
                for name in (*changed_names.splitlines(), *untracked_names.splitlines()):
                    name = name.strip()
                    if name and name not in seen:
                        seen.add(name)
                        names.append(name)
                # GitHub caps the PR file list at 3,000 entries. Commit root-level project
                # files (README.md, metadata.json, *.improj, ...) first so they stay visible
                # to reviewers ahead of large Data/ epochs that follow.
                root_files = [name for name in names if name.count('/') <= 1]
                data_files = [name for name in names if name.count('/') > 1]
                commit_batches: list[tuple[str, list[str]]] = []
                if root_files:
                    commit_batches.append(('project files', root_files))
                if data_files:
                    cli.progress(
                        f'Splitting {len(data_files)} data file(s) into push-sized chunks '
                        f'(max {GH_PUSH_MAX_FILES} files / ~2 GB each)...',
                    )
                    data_chunks = list(
                        group_files(
                            repo_root,
                            '\n'.join(data_files),
                            GH_PUSH_MAX_BYTES,
                            max_files=GH_PUSH_MAX_FILES,
                        ),
                    )
                    if len(data_chunks) == 1:
                        commit_batches.append(('data files', data_chunks[0]))
                    else:
                        total = len(data_chunks)
                        for index, chunk in enumerate(data_chunks, start=1):
                            commit_batches.append((f'data chunk {index} of {total}', chunk))
                if commit_batches:
                    count = len(commit_batches)
                    file_total = sum(len(group) for _, group in commit_batches)
                    cli.progress(
                        f'Pushing {file_total} file(s) in {count} commit'
                        f'{"s" if count != 1 else ""}...',
                    )
                    push_plan = ChunkPushPlan.create(
                        branch_name, pr_state, count,
                        actor=user, branch_was_reset=branch_was_reset,
                    )
                    if push_plan.staged:
                        cli.progress(
                            'An open pull request is updated once, after every chunk is on your fork.',
                        )
                        # Side branches left by earlier runs of this project are removed
                        # before this run starts. Recent ones need the user's go-ahead,
                        # except those that earlier attempts of this run made.
                        cleanup = remove_leftover_staging_branches(
                            git, branch_name,
                            confirm_recent=ask_about_recent_staging_branches,
                            own=own_staging_branches,
                        )
                        if cleanup.removed:
                            cli.progress(
                                f'Removed {len(cleanup.removed)} leftover side branch'
                                f'{"es" if len(cleanup.removed) != 1 else ""} from earlier runs.',
                            )
                        if cleanup.failed:
                            print_leftover_branches_kept(
                                user, target_repo, cleanup.failed, cli.gh_executable,
                            )
                        # Recorded before the first push, so a failed attempt is covered.
                        own_staging_branches.append(push_plan.staging_branch)
                    for index, (label, group) in enumerate(commit_batches, start=1):
                        cli.progress_bar(
                            index - 1,
                            count,
                            f'Commit {index}/{count}: {label} ({len(group)} files)',
                        )
                        stage_paths_with_progress(group, label=label)
                        cli.progress(
                            f'Committing {label} ({len(group)} file'
                            f'{"s" if len(group) != 1 else ""})...',
                        )
                        git(['commit', '--quiet', '--no-verify', '-m', f'{commit_verb} {label}'])
                        where = 'a side branch' if push_plan.staged else 'GitHub'
                        cli.progress(f'Pushing {label} to {where} (please wait)...')
                        git(push_plan.chunk_push_args)
                        cli.progress_bar(
                            index,
                            count,
                            f'Finished {label}',
                            final=True,
                        )
                    if push_plan.staged:
                        cli.progress('Updating the open pull request...')
                        git(push_plan.final_push_args)
                        # The pull request is already updated; a leftover branch must
                        # not fail the submission.
                        if not delete_staging_branch(git, push_plan.staging_branch):
                            print_staging_branch_left(
                                user, target_repo, push_plan.staging_branch, cli.gh_executable,
                            )
                    pushed_changes = True
                elif diff_names_deleted:
                    cli.progress('Pushing deletions...')
                    git(['commit', '--quiet', '-m', 'Delete files'])
                    git(direct_push_args(force_with_lease=branch_was_reset))
                    pushed_changes = True
                else:
                    pushed_changes = False
                    print('\n' + '=' * 60)
                    print(f'  {ICON_INFO} No changes detected — nothing to push.')
                    print('=' * 60 + '\n')

            if not ensure_remote_branch_for_pr(
                branch_is_new=branch_is_new,
                pushed_changes=pushed_changes,
                branch_name=branch_name,
            ):
                tool_exit_code = 1
                break

            pr_url = open_or_create_pull_request(
                head_branch, project_name, target_repo,
                metadata=metadata, metadata_schema=metadata_schema,
                content_category=args.content_category,
            )

            if looks_like_url(pr_url or ''):
                print_header('Pull request ready', icon=ICON_SUCCESS)
                print('  The tool opened (or tried to open) the PR in your browser.')
                print('  If the browser did not open, use this URL:')
                print(f'  {pr_url}')
                print()
                print('  Thank you for your submission!')
                print()
                break

            print_header('Finish the pull request in your browser', icon=ICON_WARNING)
            print_manual_pr_next_steps(user, head_branch, target_repo)
            # Do not sys.exit here: that runs cleanup in finally with no message and
            # looks hung after large multi-chunk pushes. Break so cleanup is visible.
            tool_exit_code = 1
            break
        except (CalledProcessError, OSError, Exception) as exc:
            if offer_network_retry('cloning or pushing your project', exc):
                cli.progress('Retrying clone and push...')
                continue
            print_header('Pull Request Failed', icon=ICON_ERROR)
            print(f'  {ICON_ERROR} Something went wrong while creating/updating the PR.')
            print(f'  {ICON_ERROR} Error: {exc}')
            print()
            print(f'  {ICON_WARNING} Some or all of your project may already have been')
            print('  pushed to your fork/branch before this failure. That is normal')
            print('  when the tool pushes in multiple commits.')
            print(f'  {ICON_INFO} Re-running on the same project is safe — it will')
            print('  only push what is still missing and open/reuse the PR.')
            print(f'  {ICON_INFO} Check your fork on GitHub if you want to confirm')
            print('  what is already there.')
            print()
            tool_exit_code = 1
            break
except KeyboardInterrupt:
    print_header('Process Aborted', icon=ICON_ABORT)
    print(f'  {ICON_ABORT} Interrupted by user (Ctrl+C).')
    print(f'  {ICON_INFO} Temporary git state will be cleaned up next...')
    print()
    tool_exit_code = 130
finally:
    cleanup_git_scratch_with_progress(git_dir)

if tool_exit_code:
    sys.exit(tool_exit_code)
