# DEEPCRAFT&trade; Pull Request Tool

This repository ships **`pr_tool`**, a dependency-free Python CLI that helps
contributors open pull requests against Infineon DEEPCRAFT&trade; GitHub repos:

| `--repo` | Target |
| --- | --- |
| `accelerators` | [deepcraft-studio-accelerators](https://github.com/Infineon/deepcraft-studio-accelerators) |
| `model-zoo-psoc` | [deepcraft-model-zoo-for-psoc](https://github.com/Infineon/deepcraft-model-zoo-for-psoc) |
| `model-zoo-aurix` | [deepcraft-model-zoo-for-aurix](https://github.com/Infineon/deepcraft-model-zoo-for-aurix) — writes `metadata.json` only; does not open a pull request |
| `extra-content` | [deepcraft-ai-hub](https://github.com/Infineon/deepcraft-ai-hub) — pushes one `metadata.json` per card, plus a Partners brand image when you give a local file, and opens a pull request. |

**End users:** see [`pr_tool/README.md`](pr_tool/README.md) for full usage,
options, project layouts, and troubleshooting.

**Requirements:** Python 3.10+, git 2.43+ (2.16.2+ on Windows), GitHub CLI
(bundled `pr_tool/gh.exe` or on `PATH`).

### Quick usage

From `pr_tool/`, run the tool against whichever target repo fits your project
and point `--path` at your project folder on disk:

```bash
cd pr_tool
python ./pr_tool.py --repo <target> --path <project-path>
```

Replace `<target>` with `accelerators` or `model-zoo-psoc`. The tool handles
GitHub auth, fork sync, branching, push, and opens the PR in your browser.

## File reference

| Path | Description |
| --- | --- |
| **`README.md`** | Maintainer guide (this file): architecture, extension points, testing, contributing. |
| **`.gitignore`** | Ignores local scratch, virtual environments, and OS artefacts. |
| **`scripts/parse_master_json.py`** | Fetches the DEEPCRAFT AI Hub `master.json` (or reads a local copy) and prints unique catalog values for `domain`, `application`, `use_case`, `kit`, `device`, and brand fields. Use the output to update `metadata/choices.py` manually. |
| **`pr_tool/README.md`** | End-user documentation: step-by-step usage, metadata behaviour, CLI flags, examples, troubleshooting. |
| **`pr_tool/pr_comment.py`** | Reviewer comment posted after a new pull request is created, including the GitHub post. `REVIEW_NOTES` lists the checks: new catalog entries, a new partner, and a new project image. Add a function there to flag something else. |
| **`pr_tool/updater.py`** | On startup, updates a non-git copy of the tool to the latest `main` commit (skipped for git checkouts, `--no-update`, or when `BASE_REPO_OWNER` is not `Infineon`). |
| **`pr_tool/cli.py`** | `Cli` class wrapping `git` and `gh` subprocess calls. Resolves bundled vs system `gh`, enforces minimum git version, handles auth refresh, and prints commands when `--verbose` is set. `print_header()` prints the section headers. |
| **`pr_tool/constants.py`** | Shared settings: `TARGET_REPOS` registry, git/GitHub defaults, UI icons, column padding for choice prompts. |
| **`pr_tool/target_repo.py`** | `TargetRepo` dataclass (repo name, PR title template, layout key, ignored push dirs) and registry validation against known layouts. |
| **`pr_tool/project_layouts.py`** | Project folder validators registered in `LAYOUTS` (accelerators, model-zoo, and the shared `metadata_only_layout`). Also `title_with_spaces()` and `fixed_metadata_title()`, which turn a CamelCase, snake_case, or kebab-case folder name into a spaced title. |
| **`pr_tool/submission_exclusions.py`** | Git/Python paths excluded from layout checks and PR push (`pyvenv.cfg` / `conda-meta/` detection). |
| **`pr_tool/input.py`** | Argparse setup, `--repo` / `--path` / metadata CLI flags, and `Input.collect_metadata()` delegating to the metadata engine. |
| **`pr_tool/validation.py`** | Validates project layout and loaded `metadata.json` (missing fields, values outside AI Hub suggested lists, derived-field repair). For a value outside the suggested lists it prints the metadata overview with the warning, then asks whether to keep the new entries, modify only the fields that hold them, modify the entire metadata, or abort. An identifier-style title is cleaned when that still fits in 40 characters: CamelCase gains spaces (`ArcFace` → `Arc Face`), and snake_case or kebab-case separators become spaces (`keyword_detection` → `Keyword Detection`), including a `-` or `_` at either end. |
| **`pr_tool/image_selector.py`** | Loads `images.json`, exposes available tags/images, and picks the best tag overlap for auto-selection (fallback `deepcraft.webp`). |
| **`pr_tool/images.json`** | Shipped catalog of `{name, tags}` entries used for thumbnail/main image selection. |
| **`pr_tool/utils.py`** | `group_files()` splits diffs into push chunks under GitHub's ~2 GB and ~2,500-file limits; readonly cleanup helper for git scratch removal. |
| **`pr_tool/chunk_push.py`** | Decides where each commit chunk is pushed. `ChunkPushPlan` builds the `git push` arguments: with an open pull request and more than one chunk, chunks go to a side branch named `pr-tool-chunks/<branch>/<account>-<UTC time>`, then the pull request branch is pushed once and the side branch deleted, so the PR build runs only on the finished submission. Each run has its own side branch, so two runs never share one. The delete is retried; if the branch still cannot be removed the submission is not failed, and the tool prints the command that removes it. When the next staged push starts, side branches of the same project more than 24 hours old are removed. A younger one is listed and the user is asked whether to delete it, since a run still going might be using it. A retry after a network failure removes the side branch its own failed attempt left, without asking. A branch that cannot be deleted is listed with the `gh` command that removes it. Otherwise chunks go straight to the branch. On Ctrl+C, or on a failure the user does not retry, `abandon_staging_branches()` deletes this run's side branches with one attempt each, or they are listed with the `gh` command. The git helpers take the tool's `Cli.git`; the rest only builds arguments. `pr_tool.py` runs the commands and prints the messages. |
| **`pr_tool/staging_messages.py`** | Messages about side branches: the list printed when leftover branches cannot be removed before a run, the question about recent ones (`ask_about_recent_staging_branches()`), and the summary after Ctrl+C or a failure that names branches still on the fork. |
| **`pr_tool/push_failure.py`** | The "Pull Request Failed" message. `is_rejected_update()` recognises a push refused because the fork branch moved after the run started (git's non-fast-forward, fetch first, or stale info). `print_pull_request_failure()` says whether the pull request was changed. |
| **`pr_tool/gh.exe`** | Bundled GitHub CLI for Windows (preferred over `PATH` when present). |
| **`pr_tool/LICENSE`** | License text for the tool distribution. |
| **`pr_tool/metadata/__init__.py`** | Public metadata API: `collect_metadata`, `finalize_metadata`, `format_metadata_json`, `get_metadata_schema`. |
| **`pr_tool/metadata/schema.py`** | `FieldSpec` and `MetadataSchema` types, field kinds, CLI flag registration per field. |
| **`pr_tool/metadata/schemas.py`** | Per-repo metadata schemas (`SCHEMAS`). Defines field order and composition for accelerators, model-zoo-psoc, model-zoo-aurix, and the five extra-content card types. |
| **`pr_tool/metadata/choices.py`** | Suggested values (sensors, domain, kit, …), brand definitions, and link builders for each repo. |
| **`pr_tool/metadata/rules.py`** | Autoselection rules: kit→device, type→workflow, sensor→domain, application→use case and project image, and domain→use case and project image. Add a rule by extending the mapping in this file. |
| **`pr_tool/metadata/engine.py`** | Walks the schema to collect metadata interactively: derived device/workflow/algorithm, brand handling, links, the suggested project title, and schema-ordered output. |
| **`pr_tool/metadata/improj.py`** | Reads `{Project}.improj` `<ProjectType>` and maps it to `algorithm` (and vision defaults for object detection / image classification). |
| **`pr_tool/metadata/prompts.py`** | Interactive prompts (`input_str`, `input_choice`, `input_choices`, confirmations) including custom-value title-casing. A new project title starts from the folder name with spaces inserted, already on the input line. A saved value lists Enter, which keeps it, then `1` to modify it in place. On a numbered list, Modify places the list numbers on the input line. Any other answer is refused. |
| **`pr_tool/metadata/long_description_prompt.py`** | Long-description prompt. The terminal takes plain text of any length, without line breaks. Notepad takes plain text, Markdown, or HTML, and opens with a short instruction note labeled [ INSTRUCTIONS ]. It ends with [ LONG DESCRIPTION ] - Write it below, and the description is written on the following lines. With no saved text, Enter is plain text and `1` opens Notepad. After the text is entered, Enter confirms it, `1` changes it in the terminal, and `2` opens Notepad. |
| **`pr_tool/metadata/long_description.py`** | Keeps plain long-description text as-is; converts Markdown to HTML; validates Markdown and text HTML (allowed tags, matching tags, safe links; no images/scripts). |
| **`pr_tool/metadata/video_link.py`** | Accepts a single video URL (YouTube, Vimeo, Dailymotion, Wistia, Loom, or a direct video file). Rejects playlists, collections, channels, and regular web pages. Links with a start time (such as `?t=42`) are accepted. |
| **`pr_tool/metadata/link_live.py`** | Live check of the custom links in an existing `metadata.json`: the webpage links of an extra content card (including Contact Us), the address of a new brand or partner, and the video. Links the tool adds itself (Studio download, GitHub, Model Zoo) and the address of a catalogue brand are not asked. An address that responded is not asked twice. A link that does not respond is listed and cannot be kept: its field is asked again until the link is modified or removed. |
| **`pr_tool/metadata/link_check.py`** | Requests a brand URL or video link. `ensure_https_scheme` adds `https://` to a brand, video, or webpage link typed without a scheme. A working address prints "Link approved". A HEAD request is retried with GET when the server rejects HEAD. A request is given up after 15 seconds in total, so an address that never answers does not block the tool. YouTube and Vimeo video links are checked through their oEmbed endpoints, since YouTube answers HTTP 200 even for a missing video. A video that exists prints "Video approved". The YouTube reply's title is kept for the video recap and is not written to `metadata.json`. |
| **`pr_tool/metadata/video_prompt.py`** | Optional video prompt for one video: title (max 40 characters), description (max 300 characters), and link. The heading says to add a video link. Press Enter when there is no video to add, or type `1` to add a video. A saved video is kept with Enter, `1` modifies it, and `2` removes it. A saved title, description, or link is kept with Enter, and `1` modifies it. Three attempts on the link, empty, rejected, or not responding, return to the Videos prompt. YouTube and Vimeo links are checked against the provider. A missing video is refused, and a video that exists prints "Video approved". The recap of a YouTube link also shows the title YouTube reports, so the address can be checked against it. The address in that recap, and each address in a link recap, is shown in blue. Other video hosts print "Link approved". A link typed without a scheme gets `https://` added. An empty `videos` value is left out of `metadata.json`. |
| **`pr_tool/metadata/metric_limits.py`** | Allowed range of each numeric metric. The kit and device are asked before the metrics, and each device caps what its memory and clock can reach, such as 32 KiB of RW memory on PSOC™ 4. When several devices are listed, the least capable one sets the cap, so the model can run on every listed device: PSOC™ 6 and PSOC™ Edge together allow 1024 KiB. A device without an entry, such as a sensor, sets no cap. With no device that has an entry, the widest cap of all devices applies. Inference Time accepts 0.000001 ms (1 ns) to 5000 ms and Energy 0.0000001 to 5000 mJ for every device. A value outside its range is refused with the range and the device that sets it, also in an existing `metadata.json`. Enter cannot keep a saved value that the listed devices no longer allow. |
| **`pr_tool/metadata/metric_prompt.py`** | Optional performance metrics. Model-zoo PSOC, a Solutions card, and any later content type use one list. The Solutions figures come first, then the PSOC figures, and a shared name is kept once. Enter keeps or skips the set, 1 asks for every figure in order, and 2 removes the set. Enter on a figure skips it. A saved value is kept with Enter, and `2` removes the metric. A value must be a number, except Input Layer and Output Layer, which must be a shape such as `1x384x384x3`. Each entered value except a shape is followed by an optional note, which Enter skips. The saved list is numbered: ``1. RW Memory Usage (KiB): 48``, with ``Note: ...`` indented on the next line. Input Layer and Output Layer are asked last. In the recap only the word `Note:` is magenta. A grey line separates figures. The note description includes an example from the published baby-cry card. That recap does not repeat the entry instructions. |
| **`pr_tool/metadata/format.py`** | Pretty-prints `metadata.json` with keys in schema order. |
| **`pr_tool/metadata/image_field.py`** | Interactive and CLI-driven project image selection (`--image`, `--tag`, or pick from catalog). With no saved image, Enter auto-selects from tags and `1` picks from the catalog. |
| **`pr_tool/metadata/card_image.py`** | Optional local image published next to `metadata.json`. A content type opts in by adding its schema key to `CARD_IMAGES`, then calling `interpret_card_image` from its prompt. The file must be WebP and 16:9. Partners is the only entry today (`brand_image_id`). Choosing New Brand/Partner on an accelerator, a Model Zoo project, or another extra-content card asks `You chose to add a new brand/partner. Do you want to continue? (y/n)` first, then stores a `.webp` file name and does not publish the file. A Partners image is staged with `git add -f` in the same commit as `metadata.json`, so the pull request lists both files and a `.webp` ignore rule cannot drop the image. |

At startup, `pr_tool.py` checks that **`TARGET_REPOS` keys match `SCHEMAS`**
and that each target uses a registered **project layout**.

## Extending the tool

### How the pieces connect

```
constants.py              TARGET_REPOS   (--repo key → GitHub repo + layout)
       ↓
metadata/schemas.py       SCHEMAS        (same key → metadata.json fields)
       ↓
project_layouts.py        LAYOUTS        (layout name → folder rules)
submission_exclusions.py  filters        (git/Python artefacts → layout + push)
metadata/choices.py       tuples         (prompt suggestions)
metadata/rules.py         mappings       (kit→device, type→workflow, sensor→domain)
pr_comment.py             REVIEW_NOTES   (new values flagged on the pull request)
```

`submission_exclusions.py` is separate from `project_layouts.py` and
`validation.py`: it defines which paths are ignored when validating the
accelerator project root and which paths are never committed or pushed (for
example `.git`, `__pycache__`, `.venv`, `*.pyc`). Virtual environments are
found by walking the tree for `pyvenv.cfg` or `conda-meta/`, not only by
folder name.

| Goal | Primary files |
| --- | --- |
| New `--repo` target | `constants.py`, `metadata/schemas.py`, `project_layouts.py` |
| Metadata fields / order | `metadata/schemas.py` |
| Choice lists, brands, links | `metadata/choices.py` |
| Autoselection rules | `metadata/rules.py` |
| Sync lists from AI Hub | `scripts/parse_master_json.py` → copy into `choices.py` |
| Folder / name rules | `project_layouts.py` |
| Git/Python paths excluded from push | `submission_exclusions.py` |
| New field *kind* (rare) | `metadata/schema.py`, `engine.py`, `validation.py` |
| Long description text → HTML | `metadata/long_description.py` (Markdown becomes HTML; the stored value has no line breaks, and straight quotes are rewritten) |
| Video link checks | `metadata/video_link.py` |
| Algorithm from `.improj` | `metadata/improj.py`, `engine.py` |
| Git / PR flow | `pr_tool.py`, `cli.py` |
| Reviewer comment after a new PR | `pr_comment.py` (`REVIEW_NOTES`) |
| Publish a local image beside `metadata.json` | `metadata/card_image.py` (`CARD_IMAGES`) |

### Add a target repository

1. **`constants.py`** — add a `TargetRepo` to `TARGET_REPOS` (`key`, `repo_name`, `label`, `pr_title_template`, `project_layout`, `git_ignored_dirs`).
2. **`metadata/schemas.py`** — add a `MetadataSchema` with the same `repo_key`; register in `SCHEMAS`.
3. **`project_layouts.py`** — add or reuse a layout in `LAYOUTS`.
4. To make the target **metadata-only** (write `metadata.json` and stop, for any repo — not only AURIX&trade;), set `metadata_only=True`. Reuse `metadata_only_layout` unless the new repo needs a different project-name rule. The fields written still come only from that target's schema in `metadata/schemas.py`.

`metadata_only` is independent of the schema. `model-zoo-aurix` is the current metadata-only target; adding another one does not require a change in `pr_tool.py`.

Keys in `TARGET_REPOS` and `SCHEMAS` must match 1:1 or the tool exits on startup.

### Add or change a metadata schema

Edit `metadata/schemas.py`. Fields are `FieldSpec(key, label, kind, …)`; **tuple order = `metadata.json` key order**.

| Kind | Role |
| --- | --- |
| `text`, `long_text` | Free text |
| `single_choice`, `multi_choice` | From `choices=`; optional `cli_flag` |
| `derived_workflow` | Auto from `type`. Extra-content cards can leave it empty, and `2` removes a saved list. Solutions omits the field. |
| `derived_algorithm` | Auto from `{Project}.improj` `<ProjectType>` (accelerators) |
| `url` | Single URL |
| `image` / `image_mirror` | Thumbnail; mirror sets `main_image_id` |
| `brand` | Sets `brand_image_id` + `brand_url` |
| `videos` | Optional list of one `{title, description, link}` (single video URL; no playlists or regular pages). The heading says to add a video link. Press Enter when there is no video to add, or type `1` to add a video. A saved video is kept with Enter, `1` modifies it, and `2` removes it. A saved title, description, or link is kept with Enter, and `1` modifies it. The title is at most 40 characters and the description at most 300. An empty value is omitted from `metadata.json`. Stored after `brand_url` and before `links`. |
| `accelerator_links`, `model_zoo_psoc_links`, `model_zoo_aurix_links` | Auto link arrays |
| `metrics` | Optional labelled metrics. Model-zoo PSOC, Solutions, and later content types share one list: the Solutions figures first, then the PSOC figures. Enter on a figure skips it. Each entered value is a number inside the range the listed devices allow (see `metadata/metric_limits.py`), or a shape for Input Layer and Output Layer, and, except for Input Layer and Output Layer, may be followed by an optional note that Enter skips. See `metadata/metric_prompt.py`. |

### Update choice lists

Edit tuples in `metadata/choices.py`, or run `python scripts/parse_master_json.py` to list current AI Hub values and copy what you need. Autoselection lives in `metadata/rules.py`: update `KIT_TO_DEVICE` when adding kits, `TYPE_TO_WORKFLOW` for a new project type, and `SENSOR_TO_DOMAIN` when a sensor should set the domain. `APPLICATION_USE_CASES` and `APPLICATION_IMAGES` limit the use-case and project-image lists to the selected application. `DOMAIN_USE_CASES` limits the use-case list again to the selected domain. Project images then follow `DOMAIN_TAGS` and `CANONICAL_DOMAIN_IMAGE`: the application's images come first, the ones whose tags include the domain stay, and that domain's own image is added. Tags that belong to the other domains are left out. `DOMAIN_IMAGES` is the image list when no application is selected. Add `Brand` entries in `choices.py` for new partners. AURIX&trade; kit and device prompts use `AURIX_KIT` and `AURIX_DEVICE`, taken from published `deepcraft-model-zoo-for-aurix` metadata rather than `master.json`.

### Add a project layout

Subclass `ProjectLayout` in `project_layouts.py`, register in `LAYOUTS`, reference from `TargetRepo.project_layout`. For accelerators, root allow-list checks call `is_excluded_project_root_entry()` from `submission_exclusions.py` so git/Python artefacts do not fail validation.

### Change publish exclusions

Edit `EXCLUDED_NAMES` and `EXCLUDED_FILE_GLOBS` in `submission_exclusions.py`.
`pr_tool.py` uses `filter_submission_paths()` and `build_submission_exclude_pathspecs()` when building commits; layouts import only what they need for root checks.

## Testing locally

1. **Clone and optional venv**

   ```bash
   git clone <this-repo-url>
   cd deepcraft-studio-accelerators-pr-tool
   python -m venv .venv
   # Windows: .\.venv\Scripts\activate
   # macOS/Linux: source .venv/bin/activate
   ```

2. **Prepare a test project** on disk that matches the target layout:
   * **accelerators** — `README.md`, `metadata.json`, `<Name>.improj`, `Data/`; CamelCase name.
   * **model-zoo-psoc** — `README.md`, `metadata.json`; branch-safe folder name.
   * **metadata-only targets** (currently `model-zoo-aurix`) — any folder; the tool writes `metadata.json` and stops. No git push or pull request. A new metadata-only repo uses the same flag; only its schema is new.
   * **extra-content** — a local card folder. The card name is a lowercase URL-safe identifier. The tool writes `metadata.json`, pushes that file to `Infineon/deepcraft-ai-hub`, and opens a pull request. A Partners card can also give a local `.webp` file in 16:9; that file is committed next to `metadata.json` and listed in the pull request. Choosing New Brand/Partner on another target does not do this.

   A test folder may also be a local git repo or contain a venv; those paths are
   excluded from push and (for accelerators) from root layout validation.

3. **Run against your fork** (recommended so you do not open PRs against Infineon while developing):
   * Temporarily set `BASE_REPO_OWNER` in `constants.py` to your GitHub user/org.
   * Run from `pr_tool/` with verbose output:

     ```bash
     python ./pr_tool.py --repo <target> --path <test-project-path> -v
     ```

   * Confirm metadata, push, and PR creation behave as expected for your change.

4. **Revert test-only edits** (especially `BASE_REPO_OWNER`) before committing.

Use `-v` to see every `git` and `gh` command; that is the first place to look when something fails.

## Submitting changes to this repository

When you have modified the PR tool itself:

1. Create a feature branch from `main`.
2. Commit focused changes with a clear message (what and why).
3. Open a pull request against `main` of **this** repository (`deepcraft-studio-accelerators-pr-tool`), not the Infineon target repos.
4. In the PR description, summarise the change and how you tested it (target repo used, commands run, edge cases checked).
5. If you added a `--repo` target, new metadata fields, or layout rules, note any follow-up needed on the Infineon side (catalog updates, hub changes, etc.).

## License

See the upstream Infineon target repositories for licensing of published content.
