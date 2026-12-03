# DEEPCRAFT&trade; Pull Request Tool

A small Python command-line utility for opening pull requests against Infineon
DEEPCRAFT&trade; GitHub repositories:

* [Infineon/deepcraft-studio-accelerators](https://github.com/Infineon/deepcraft-studio-accelerators) (`--repo accelerators`)
* [Infineon/deepcraft-model-zoo-for-psoc](https://github.com/Infineon/deepcraft-model-zoo-for-psoc) (`--repo model-zoo-psoc`)
* [Infineon/deepcraft-model-zoo-for-aurix](https://github.com/Infineon/deepcraft-model-zoo-for-aurix) (`--repo model-zoo-aurix`) — **metadata file only**; the tool does not fork, push, or open a pull request
* [Infineon/deepcraft-ai-hub](https://github.com/Infineon/deepcraft-ai-hub) (`--repo extra-content`) — **one `metadata.json` per card**, pushed under a content folder, with a pull request.

The tool wraps `git` and the bundled GitHub CLI (`pr_tool/gh.exe`) to automate the whole workflow
for you:

1. Authenticates using your GitHub account.
2. Forks the selected Infineon repository to your account (or syncs an existing fork).
3. Creates / switches to a branch named after your project.
4. Commits and pushes your project's files (splitting large change sets into
   chunks under GitHub's ~2 GB per-push limit and about 2,500 files per
   commit, so large Data folders stay reliable). When a pull request is
   already open and the update takes more than one chunk, the chunks go to a
   side branch and the pull request branch is updated once, after the last
   chunk, so the pull request build runs on the finished submission.
5. Opens the resulting pull request in your browser.

The same command can also be used to **update** an existing pull request &ndash;
just re-run it after making changes to your project.

## Requirements

* **Python 3.10** or newer
* **git 2.43** or newer
  * On Windows, git 2.16.2+ is also accepted &mdash; the tool will run
    `update-git-for-windows` automatically to bring it up to date.
* **GitHub CLI** (`gh`) &mdash; the copy **bundled** as `pr_tool/gh.exe` is used
  when present; otherwise `gh` on your `PATH`. Each binary has its own login
  (install from [cli.github.com](https://cli.github.com/) if needed).
* A **GitHub account**

No additional Python packages are required &mdash; the tool only uses the
standard library.

On startup the tool checks GitHub and updates itself to the latest published
copy, unless you pass `--no-update` or you are running from a git checkout
(use `git pull` in that case). A failed update does not stop the run.

Project image names and tags are read from **`pr_tool/images.json` only**
(shipped with the tool). The catalog is not downloaded from the network.

## Target repositories (`--repo`)

| `--repo` value | GitHub repository | Project layout |
| --- | --- | --- |
| `accelerators` | `Infineon/deepcraft-studio-accelerators` | `accelerator_layout` (DEEPCRAFT&trade; Studio, below) |
| `model-zoo-psoc` | `Infineon/deepcraft-model-zoo-for-psoc` | `model_zoo_psoc_layout` (README + metadata only) |
| `model-zoo-aurix` | `Infineon/deepcraft-model-zoo-for-aurix` | `metadata_only_layout` (metadata-only target: writes `metadata.json`; no publish) |
| `extra-content` | `Infineon/deepcraft-ai-hub` | `ai_hub_card_layout` (pushes `<folder>/<name>/metadata.json` and opens a pull request) |

Every publishing layout requires **`README.md`** and **`metadata.json`** at the project root.
A metadata-only target (currently `model-zoo-aurix`) only writes `metadata.json` and does not publish.
`extra-content` publishes the metadata file only. See [Extra content](#extra-content---repo-extra-content).

The `--repo` argument is **required** on every run.

## Project layout requirements (`--repo accelerators`)

Before running the tool for **accelerators**, make sure your project directory has the following
layout. The tool validates this before doing anything.

**Required items** (must be present at the project root):

* `README.md`
* `metadata.json`
* `<ProjectName>.improj`
* `Data/`

**Allowed items** (optional, may be present):

* `*.im*` files (other DEEPCRAFT&trade; Studio files)
* `Models/`
* `PreprocessorTrack/`
* `Resources/`
* `Tools/`
* `Units/`

Anything else at the project root will cause the tool to fail with a clear
error message (see [Local git and Python environments](#local-git-and-python-environments)).
Folder and file names are **case-sensitive** and must match exactly
(e.g. `Models/`, not `models/`; `Data/`, not `data/`).
The `Models/` and `PreprocessorTrack/` directories are tracked
in your project but are **not** pushed to GitHub.

The project name **defaults to the project folder's name** and is used as
both the **branch name** and the **PR title prefix** on GitHub (e.g.
`Accelerator MyAudioClassifier`). It must be in **CamelCase**, e.g.
`MyAudioClassifier`. It must not be the name of a Studio template, such as
`EmptyProject` or `ModelEvaluation`. You can override it with `--name <CamelCaseName>` if
the folder name doesn't match the desired project name.

## Project layout requirements (`--repo model-zoo-psoc`)

For the [Model Zoo for PSOC&trade;](https://github.com/Infineon/deepcraft-model-zoo-for-psoc),
the project folder must include **`README.md`** and **`metadata.json`** at its
root. Other files and folders at the root are allowed (for example deployment
code, HEX files, or model assets).

The project name defaults to the project folder name and is used as the
**branch name** on GitHub (for example `ArcFace`, `Yolov8nPose`, or
`EfficientNetV2-S`). The pull request title is `Model Zoo PSOC <project name>`.
It must be safe for a **local folder name and a Git branch**:
letters, digits, `.`, `_`, and `-` are allowed; it must start and end with a
letter or digit; **spaces are not allowed** (and characters such as `\ / : * ? "
< > | ~ ^ [` are rejected).

## Metadata-only targets

A metadata-only target writes `metadata.json` in the folder you pass with `--path` and then stops. It does not fork the repository, push files, or open a pull request. `README.md` is optional. The project name defaults to the folder name and must be folder- and branch-safe (same rules as Model Zoo for PSOC&trade;). If that folder does not exist yet, the tool asks before creating it.

This behavior comes from the target setting, not from a particular repository. `model-zoo-aurix` is the metadata-only target today. Another repository added later with the same setting follows this path automatically; its `metadata.json` fields come from its own schema.

## Extra content (`--repo extra-content`)

This target publishes one card to [Infineon/deepcraft-ai-hub](https://github.com/Infineon/deepcraft-ai-hub), a public repository. `--path` is the local folder where `metadata.json` is saved. If that folder does not exist yet, the tool asks before creating it. The tool pushes only that file to `<folder>/<card name>/metadata.json` and opens a pull request. When the card folder is built from the title, the confirmation question `Proceed with this metadata?` is followed by a line such as `metadata.json will be saved in this folder: <folder>\<card folder>`, so you can check the location before you confirm. A local `README.md` is optional and is not pushed.

The tool asks for the content folder in a menu before anything else when the path has no `metadata.json`, and when you pass `--override-metadata`. When the path already contains `metadata.json`, the tool loads that file and takes the content type from its `type`. The menu is skipped, and the saved `type` stays as it is. Choosing to modify the metadata then asks the fields for that content type.

The content folders are:

| Menu | Description | Published path | `type` |
| --- | --- | --- | --- |
| Getting Started | Guides, tutorials, and introductory material on Edge AI | `getting_started/<name>/metadata.json` | Getting Started |
| Resources | Blog posts, articles, white papers, and other reading on Edge AI | `resources/<name>/metadata.json` | Resources |
| Partners | Partner profiles that highlight partners and their Edge AI offerings | `partners/<name>/metadata.json` | Partners |
| Solutions | Production-ready Edge AI solutions with performance metrics | `solutions/<name>/metadata.json` | Solutions |
| Tools | DEEPCRAFT&trade; tools for developing and deploying Edge AI models | `tools/<name>/metadata.json` | Tools |

A Partners card asks for the brand or partner name instead of a project title. The name keeps a trademark or registered mark, such as ™ or ®, and `(TM)`, `(SM)`, or `(R)` is stored as that mark. The use-case list keeps the general use cases, such as Edge AI, as well as the ones that fit the selected application and domain. The brand step is one numbered prompt. It lists the known brands with New Brand/Partner selected, and that choice is kept automatically, so the next questions are the brand image file name and the brand URL. The image is a `.webp` file name, such as `acme.webp`, or a path to a local `.webp` file. A local file is checked: it must be WebP, and its width and height must be 16:9, such as 1920x1080. The name stored in `metadata.json` is that file's name, and the file is pushed into the same folder as `metadata.json`. A file name with no local file is stored as typed, and no image is pushed. This local-file check is only for a Partners card. Choosing New Brand/Partner on an accelerator, a Model Zoo project, or another extra-content card asks `You chose to add a new brand/partner. Do you want to continue? (y/n)`. No returns to the brand list. Yes stores a `.webp` file name and does not check or push the file. When a Partners image is included, it is in the same commit as `metadata.json`, so the pull request lists both files. A git ignore rule for `.webp` does not leave the image out. The URL is the company or brand home page. The Brand URL prompt shows its instructions between two grey lines, as the Links prompt does. A new brand image is expected, so loading the saved file does not ask you to review it. Choosing modify after the overview asks every field again, but a new brand or partner entered earlier is shown as the current value at Brand. Enter keeps it with its image and URL, and nothing is asked again. Typing the New Brand/Partner number edits it instead. Those notes follow the field names after a dash. `thumbnail_image_id` and `main_image_id` are that brand image, so the project image question is not shown. Links ask for pages that describe the company or brand focus and main activities. Contact is the next numbered step. It asks for one recommended link, with the URL prompt named CONTACT URL, to a page where people can reach the company or brand. The link is stored in `links` with the label Contact Us. The prompt asks for a link title and a link description. They are stored as heading and sub-heading, and start as Contact Us and “Reach out to us to take the next step and turn your ideas into a reality”. Both can be changed.

Every card is collected in the Accelerator and AURIX order. Solutions does not ask for workflow. The other cards include algorithm and workflow. The same fill-in rules apply: a `.improj` sets the algorithm, a vision algorithm sets the camera, kit, and device, sensors set the domain, and a known kit sets the device. Algorithm and workflow can be left empty. Press Enter leaves an empty list out of `metadata.json`. A saved list is kept with Enter, `1` modifies it, and `2` removes it. `videos` is optional on every card and is stored after `brand_url`. A field that Accelerators and AURIX do not have is asked after links. On Resources, the resource type is asked first. In the file, `id` (the card folder, filled in for you) is still the first key, `content_type` is still stored immediately after `type`, and an optional `published_date` is last. Press Enter when there is no date to add, or type `1` to enter one as YYYY-MM-DD. A saved date is kept with Enter, `1` modifies it, and `2` removes it. Sensors, domain, and use case may be left empty on Resources, and `2` removes a saved list. Solutions adds optional performance metrics after links. The same list is used for a Model Zoo PSOC project and for any later content type. The Solutions figures come first: RW Memory Usage (KiB), RO Memory Usage (KiB), and Inference Time (ms). The PSOC figures follow, and Inference Time is not asked again: Model Weight (MB), Scratch Pad Size (MB), Compute (MC), and Energy (mJ). Input Layer and Output Layer are asked last. Enter skips the set. Choosing to enter them asks for each figure in that order, and Enter skips a figure. A saved value is kept with Enter, and 2 removes that figure. Each value must be a number, except Input Layer and Output Layer, which must be a shape such as 1x384x384x3. The prompt shows what that figure measures. KiB is kibibytes, 1024 bytes. An optional note follows each entered value, and Enter skips it. A saved note is kept with Enter, `1` modifies it, and `2` removes it. Its description includes an example, Measured on PSOC&trade; 6 (int8x8) | ml-middleware and TFLM excluded. A saved list is numbered, such as `1. RW Memory Usage (KiB): 48`, with `Note: ...` indented on the next line. Input Layer and Output Layer are last. A grey line separates figures, and only the word `Note:` is magenta. Enter keeps the list, 1 modifies the figures, and 2 removes them. A link recap is numbered, `1. Title: ...`, with `Description:` and `Link:` indented on the following lines. A grey line separates links, and the address stays blue. The prompt asks for a link title and a link description, which are stored as `heading` and `sub-heading`. A second link must use a different address. That recap does not repeat the entry instructions.

The card name of an existing `metadata.json` is the folder name, or `--name`. It is a lowercase URL-safe identifier such as `baby-cry-detection`: letters, digits, `_`, and `-`, starting and ending with a letter or digit.

Links typed without a scheme get `https://` added automatically, for both webpage links and video links. A webpage link must then be `https://`, so a typed `http://` is refused. A local or intranet address is refused: `localhost`, a single-name host such as `intranet`, a private or loopback IP, and a name ending in `.local`, `.internal`, `.intranet`, `.lan`, `.home`, `.corp`, or `.localdomain`. A video link accepts `http://` or `https://`. A webpage link and a brand URL that name a bare domain, such as `infineon.com`, are refused with a warning until `www.` is added, as in `https://www.infineon.com`, because a bare domain can resolve to addresses that only answer inside a company network. The same check runs on a link or brand URL already stored in `metadata.json`, and Enter cannot keep that address. An address that already has a prefix, such as `developer.infineon.com`, does not need it. A generated GitHub link stays `github.com`. A check on an address that does not answer is given up after 15 seconds.

When an existing `metadata.json` is loaded and passes the other checks, the links a person entered are asked whether they respond: the webpage links of an extra content card (including Contact Us), the address of a new brand or partner, and the video. Links the tool adds itself (Studio download, GitHub, Model Zoo) and the address of a catalogue brand are not asked. An address that responded is not asked twice. A link that does not respond is listed with its position, such as `links[2]`, and cannot be kept: its field is asked again, and pressing Enter to keep the link only asks the link again. The link must be modified to one that responds, or removed, as when a link is created from scratch.

A new card can use any folder with `--path`. The tool saves `metadata.json` in a subfolder named from the title. Accents become ASCII letters (`Café` → `cafe`), apostrophes are removed (`What's` → `whats`), `&` becomes `and`, and other symbols become hyphens (`DEEPCRAFT™ Studio` → `deepcraft-studio`). The pull-request branch is `<folder>-<card>`, for example `partners-acme`. The pull-request title is `AI Hub <type>: <card>`.

```powershell
python ./pr_tool.py --repo extra-content --path C:\Cards\deepcraft-studio
```

### Model Zoo for AURIX&trade; (`--repo model-zoo-aurix`)

The file matches metadata already published in the [Model Zoo for AURIX&trade;](https://github.com/Infineon/deepcraft-model-zoo-for-aurix):

* `algorithm` is chosen from the list (it is not read from an `.improj` file).
* `kit` / `device` use the AURIX&trade; and TRAVEO&trade; boards from the model zoo. Device is derived from the selected kit.
* `type` is stored as one entry, `Model Development, Model Deployment` (both are selected by default; press Enter to keep them). `workflow` is the matching pair of ML workflow values.
* `brand` defaults to DEEPCRAFT&trade; (press Enter to keep it). A brand already saved in `metadata.json` is offered instead.
* `videos` is optional and is stored after `brand_url`. Press Enter to leave it empty, or type `1` to add one video.
* `links` are filled automatically: a Model Zoo link (with heading) and a GitHub link to `.../tree/main/<project name>` (label and URL only).

```bash
python ./pr_tool.py --repo model-zoo-aurix --path C:\Projects\KeywordDetection
```

## Local git and Python environments

Your project folder may already be a git repo or contain a Python virtual
environment. That is fine: local git data, virtualenvs, and typical Python
cache folders are **not** uploaded. With `--repo accelerators`, they are also
ignored when the tool checks the project root layout.

## Usage

From the directory containing `pr_tool.py`, run:

```bash
python ./pr_tool.py --repo <target> --path <project-path>
```

`<target>` is `accelerators` or `model-zoo-psoc`. `<project-path>` is the
root of your project folder.

The first time you run the tool you will be:

1. Prompted to authenticate with GitHub in your browser (only once &ndash;
   credentials are then cached by `gh`).
2. Shown a **project summary**, then the **main steps**. A metadata-only target
   lists one step, create/review metadata.json. The other targets list that step
   and a second step, create pull request. Each step starts with its own header,
   such as "Step 1 of 2: Create/review metadata.json", in the same white-rule
   header style as the other sections. Without colour (`NO_COLOR` or no terminal) it is plain text. Choose **Yes** to continue or **Abort**.
3. Asked for **metadata** (unless `metadata.json` already exists and you did
   not pass `--override-metadata`). A few fields can be set via CLI flags on
   the first pass; the rest are prompted interactively. Each field you are asked
   shows its place among the questions, such as `(4/15)`, beside the field name.
   Fields the tool fills in automatically are not numbered and not counted: the
   workflow, the copied main image, the project links, the algorithm (unless you
   re-edit it), a domain or device that follows the sensors or kit, and, for an Object Detection or Image Classification project, the sensors and kit. The total
   is worked out from the answers so far, so it can drop once a derived field is
   reached; for example, choosing a microphone removes the domain question.

When metadata is ready, the tool shows a preview and asks:

* **y** &ndash; save `metadata.json`. For a target that opens a pull request, the
  tool then shows a submission summary (target, repository, path, branch),
  names the steps that follow (fork and sync, push, create and open the pull
  request), and asks "Proceed with pull request?" as a y/n menu. Declining keeps the
  saved file and does not fork, push, or open a pull request. A metadata-only
  target stops after saving, with no further question.
* **n** &ndash; modify the metadata (previous values are kept as defaults).
* **a** &ndash; abort without saving.

When the push completes, the tool creates or reuses the pull request (retrying
and using the GitHub API when ``gh pr create`` struggles with very large
diffs), waits until GitHub exposes it (up to about 5 minutes), then opens it
in the browser and prints the PR URL. If creating the pull request still fails, it
opens the GitHub compare page so you can click **Create pull request**, and
also prints fork/repo links plus the compare URL.

When the pull request was just created and the metadata contains values that
are not in the tool's lists, the tool posts a review comment on it. The comment
opens with a bold **NEW VALUES DETECTED** heading and the sentence
"The metadata file of this project contains new values to be reviewed."
Below that, each new catalog entry (a sensor, kit, use case, and so on) and
each new project image is a list line. A new partner is called out in its own
highlighted block. Re-running against an open pull request does not post that
comment again. `pr_comment.py` builds the lines and posts the comment, using
the same `gh` calls as the rest of the tool.

### Interactive metadata

Suggested values for list fields (sensors, domain, kit, …) come from the
DEEPCRAFT&trade; AI Hub catalog. Prompt order matches the metadata schema for
your selected `--repo`. In a terminal, field names in the prompts are shown in green capitals, and a list field's `(s)` is shown as `(S)` in the same style. The metadata.json overview shows its keys in green but in lower case, as they appear in the file. The `====` rule that starts each field prompt stays white. Rules inside a field, such as the ones around a warning or the Notepad confirmation, are grey. The `Current value:` label and retry messages are shown in yellow. Keys you type, the numbers in a choice list, and the field counter such as `(4/15)`, are shown in cyan. A video or webpage address in a recap is shown in blue. `Tag(s)` and `Image` in the project-image prompts are capitals without green. Under the metadata step header, `Color Code:` lists each colour on its own line, and magenta marks other highlighted items such as the `metadata.json` name in the overview heading. Set `NO_COLOR` to turn colour off. The saved file stays plain text. When a field already has a saved value, that value is shown above the input. Enter is listed there and keeps it. `1` modifies the current value, which places it on the input line for editing. On a numbered list, that edit line shows the list numbers (`1, 2`) rather than the names. A saved value that is not in the list stays as text. Anything else is refused, so a stray keystroke cannot replace the saved value. On a choice prompt, a number from the list is typed only after `1`. A metric with no saved value lists Enter as the way to skip it.

| Topic | Behaviour |
| --- | --- |
| **Title** | On a new metadata file, the project folder name is placed on the input line as a cleaned title. A line under the field name says that the text below is suggested from the folder name, and a grey line separates that note from the input, as on the description prompts. CamelCase gains spaces (`MyAudioClassifier` → `My Audio Classifier`). Snake_case, kebab-case, and a dot between words become spaces, and a lowercase word gains a capital first letter (`keyword_detection` → `Keyword Detection`, `EfficientNetV2-S` → `Efficient Net V2 S`). A `-` or `_` at the start or end is removed (`-Aurix-ForATV_Testing_` → `Aurix For ATV Testing`). Capitals already in the name stay (`PSOC_EDGE` → `PSOC EDGE`). Press Enter to keep it, or edit it first. `--title` uses the text you pass. An existing `metadata.json` title in one of those forms is updated the same way, when the cleaned title still fits in 40 characters. A note on each change is printed between two dash lines, just below the metadata overview. A title that already has spaces stays as saved. For accelerators, a title that equals a Studio template title, such as `Empty Project`, is refused. |
| **Long description** | The prompt asks for more than one sentence, preferably below 2000 characters. Press Enter for plain text of any length in the terminal, entered without line breaks, or type `1` to open Notepad for plain text, Markdown, or HTML. Notepad opens with a short instruction note labeled [ INSTRUCTIONS ]. Short lines separate its sections. It ends with [ LONG DESCRIPTION ] - Write it below, and the description is written on the following lines. Those instruction lines are not saved, including when some of them are deleted; the remaining text is the description. Press Enter to confirm the text, type `1` to change it in the terminal, or type `2` to open it in Notepad. After plain text, the text you typed is left on the input row. A saved value is shown first. Enter is listed with the other choices and keeps it, `1` replaces it with plain text, and `2` modifies it in Notepad. Headings and images are not accepted. **Plain text** is stored without line breaks. **Markdown** from Notepad is converted to HTML and stored without line breaks. **Text HTML** from Notepad must use the tags in [Long description tags](#long-description-tags). Straight `"` in the text is stored as curly quotes, and HTML attributes use single quotes, so the value stays valid inside `metadata.json`. |
| **Sensors, domain, use case** | Select from the lists the tool shows. Sensors are grouped under their domain, each domain as a column with its sensors listed below it. The sensor number starts in the same column as the domain name. A domain with more than four sensors continues in the next column, three or four sensors each. A new value is accepted only if none of the listed options fits, and only after you confirm it. Domain follows the sensors: see **Sensors → domain** below. Use cases follow the selected application: see **Application → use case and image** below. |
| **Application → use case and image** | The use-case list, and the project-image names and tags, are limited to the selected application. Smart Home does not offer traffic use cases, and Wearables does not offer industrial images. Several applications show the combined list. The use-case list is limited again by the selected domain, which follows the sensors. Audio does not offer gesture or touch use cases, and a microphone with Smart Home keeps the sound use cases. Several domains show the combined use-case list. When no use case fits both, the list follows the domain. Project images start from the selected application, then keep the images whose tags include the selected domain, and add that domain's own image. Automotive with Vision offers ``vision.webp`` and the automotive images that carry a vision tag. The tags are the tags on those images, without tags that belong to the other domains, so Vision leaves out audio, radar, motion, and the rest. An application image with no tag for the selected domain drops out, including the suite image. When no application image carries the domain's tags, the application's images are kept and the domain's own image is added, so Automotive with Gas offers the automotive images and `environment_nature_monitoring.webp`. Other, or an application or domain with no mapping, skips that side of the filter. A use case already saved in metadata.json stays the current value, including one that is not in the suggested list, and Enter keeps it. An Object Detection project always offers the Object Detection use case, and an Image Classification project always offers Image Classification, even when the filters would leave them out. |
| **Sensors → domain** | When every selected sensor belongs to one domain, that domain is set automatically. Microphone alone is Audio. Camera or TOF camera, including both together, is Vision. Radar, gas, and pressure map to the domain of the same name. UWB, WiFi, and Bluetooth are Radar. Other, or a custom sensor, leaves the full domain list open. Capacitive and inductive sensing are Touch. Current, voltage, and power are Electrical Signals. Temperature and humidity are Temperature and Humidity. IMU, accelerometer, gyroscope, magnetometer, Hall sensor, vibration, torque, RPM, and speed are Motion and Vibration. DPS is Pressure, with the other pressure sensor: Infineon DPS310 and DPS368 are digital barometric pressure sensors. Sensors from different domains select every one of those domains, with no further prompt. |
| **Other choices** (kit, device, …) | Pick by number from the AI Hub list, or type a custom value (one confirmation). These prompts show the same reminder as sensors, domain, and use case: enter a new value only if none of the listed options fits. Custom text is title-cased (`smart home` → `Smart Home`). **Application**, **project type**, and **algorithm** must be chosen from the list, so they do not show that reminder. |
| **Kit → device** | Device is derived from kit(s) and is not asked again when you re-edit metadata. A custom kit name still prompts for device. |
| **Type → workflow** | Pick one or both types (`1,2`); workflow is set automatically. |
| **Brand** | Infineon, a listed partner, or **New Brand/Partner** (custom image + URL). A URL typed without a scheme gets `https://` added. It must then be an absolute `https://` address, such as `https://acme.example`, so a typed `http://` is refused. The tool requests that address. A working address prints "Link approved". An address that does not respond is refused. Model Zoo for AURIX&trade; defaults to DEEPCRAFT&trade;. On a Partners card, New Brand/Partner is selected and kept automatically, so the brand image and URL come next. That image answer can be a file name or a path to a local `.webp` file. A local file must be WebP and 16:9. Its file name is stored, and the file is committed next to `metadata.json` in the same pull request. Choosing New Brand/Partner on any other target asks `You chose to add a new brand/partner. Do you want to continue? (y/n)`. No returns to the brand list. Yes then asks only for a `.webp` file name. That name is stored, and the file is not checked or pushed. |
| **Links** | Filled automatically (accelerators: Studio + GitHub; model-zoo PSOC&trade;: GitHub; model-zoo AURIX&trade;: Model Zoo + GitHub). An accelerators link whose URL still contains `_studio_templates` is refused until it is replaced. |
| **Videos** | Optional. One entry, with `title`, `description`, and a **single-video** `link` (YouTube, Vimeo, Dailymotion, Wistia, Loom, or a direct video file). Title and description are stored as one line. The title is at most 40 characters and the description at most 300. A straight `"` becomes a curly quote so the value stays valid inside `metadata.json`. A link typed without a scheme gets `https://` added. The prompt follows the other fields: the heading says to add a video link. Press Enter when there is no video to add, or type `1` to add a video. A saved video is kept with Enter, `1` modifies it, and `2` removes it. A saved title, description, or link is kept with Enter, and `1` modifies it. On the video link, 3 attempts return to this prompt. An empty entry, a rejected link, and a link that does not respond each count as one attempt. For YouTube and Vimeo the tool asks the provider whether that video exists, because YouTube answers for a missing video as well. A missing video is refused. A video that exists prints "Video approved". The video recap then shows the title YouTube reports for that address, so the link can be checked against it. That title is not written to `metadata.json`. When YouTube does not provide one, the line is left out. The address in the video recap, and each address in a link recap, is shown in blue. Dailymotion, Wistia, Loom, and a direct video file are checked like a brand URL and print "Link approved". An empty `videos` value is left out of `metadata.json`. YouTube playlists, other collections, and regular web pages are rejected. A link with a start time, such as `?t=42` or `#t=30s`, is accepted and saved as typed. An existing `metadata.json` with no `videos` field keeps that omission until you choose to modify the metadata. Modifying the metadata asks for the video together with the other fields. More than one saved video must be replaced by one video or left empty. |
| **Image** | Auto-pick from `images.json` by tags, or choose interactively. With no saved image, Enter auto-selects from tags and `1` picks from the catalog. A saved image is kept with Enter; `1` auto-selects and `2` picks from the catalog. `--image` / `--tag` skip the prompt. |
| **Accelerators only** | First pass: `algorithm` from `{Project}.improj` `<ProjectType>`; for `ObjectDetection` / `ImageClassification` also auto-sets `sensors=Camera`, `domain=Vision`, and Edge kit/device. After the metadata overview, choose **n** (Modify the metadata) to re-edit every field, including those defaults. When the overview warns about new entries, the answers are different, see below. |
| **Model zoo PSOC&trade; only** | `metrics` optional. The prompt uses the same list and note as a Solutions card: the Solutions figures come first, then the PSOC figures. Enter skips or keeps the set, 1 asks for each figure in order, and 2 removes the set. Enter on a figure skips it. A saved value is kept with Enter, and `2` removes the metric. An optional note follows each entered value except Input Layer and Output Layer, and Enter skips it. The note prompt stays under that figure, indented, as in `Note for Energy (mJ)`, rather than starting a new field. The saved list is numbered, `1. Energy (mJ): 4`, with `Note: ...` indented on the next line. Input Layer and Output Layer are asked last and must be a shape such as `1x384x384x3`. Every other metric must be a number inside the range of the listed devices (see `metadata/metric_limits.py`). Each device caps what its memory and clock can reach, such as 32 KiB of RW memory on PSOC&trade; 4, and when several devices are listed the least capable one sets the cap, so PSOC&trade; 6 and PSOC&trade; Edge together allow 1024 KiB. A sensor or a custom device sets no cap, and with no capped device the widest cap applies. Inference Time accepts 0.000001 ms (1 ns) to 5000 ms and Energy 0.0000001 to 5000 mJ. A value outside its range is refused with the range and the device that sets it, and Enter cannot keep a saved value that the listed devices no longer allow. `videos` optional. |
| **Model zoo AURIX&trade; only** | Metadata file only (no pull request). `algorithm` is prompted. Kits and devices are the AURIX&trade;/TRAVEO&trade; boards. `type` is one combined value. `brand` defaults to DEEPCRAFT&trade;. `videos` optional. No `metrics`. |

All fields are required except **videos** (all three targets) and **metrics** on `model-zoo-psoc`. `model-zoo-aurix` does not include metrics. HTML in the long description is optional. Whatever form you enter is stored without line breaks.

### Long description tags

Plain text with none of this markup is stored as plain text. Markdown is converted into the same tags. Images, media, scripts, comments, and any attribute other than `href` are rejected.

| Tag | Use | Status |
| --- | --- | --- |
| `p` | Paragraph | Accepted |
| `br` | Line break | Accepted |
| `h1`–`h6` | Headings. Markdown `#` headings use the same code | Implemented, turned off |
| `ul`, `ol`, `li` | Lists | Accepted |
| `strong`, `b` | Bold | Accepted |
| `em`, `i` | Italic | Accepted |
| `a` | Link. The only allowed attribute is `href` (`http`, `https`, `mailto`, `#fragment`, or a root-relative path) | Accepted |
| `blockquote` | Quotation | Accepted |
| `code` | Inline code | Accepted |
| `pre` | Code block, together with `code` | Accepted |
| `hr` | Horizontal rule | Accepted |

If **`metadata.json` already exists**, the tool loads it first: missing fields
are prompted; values not in the AI Hub–based suggested lists show a warning.
It is common for new projects to use values that are not yet in the catalog,
and a new partner on an accelerator or model-zoo card always shows here, as "a new partner, not one of the known
brands". A Partners card does not show that warning, because a new brand image is the normal value there, so a new brand alone does not trigger the new-entries question. On a Partners card the image is a `.webp` file name, such as `acme.webp`, or a path to a local `.webp` file that is WebP and 16:9. A local file is committed next to `metadata.json`. On any other target, New Brand/Partner still stores only a `.webp` file name. A brand URL typed without a scheme gets `https://` added, and it must then be an absolute `https://` address, such as `https://acme.example`. The tool requests it to confirm that it responds. A working link prints "Link approved" before the prompt continues. You
can continue, edit `metadata.json`, or re-run with `--override-metadata`.

When a value is not in the suggested lists, the tool first prints the `metadata.json` overview, then the warning, so the whole file can be checked before choosing. The question names the fields that hold the new entries and offers four answers: `y` keeps the values because the new entries are meant to be new, `n` modifies only the fields with new entries (for a new brand, only Brand), `m` modifies the entire metadata whether or not an entry is new, and `a` aborts without saving. Choosing `m` asks every field with the saved values as defaults, as the Modify answer on the final overview does. After either modify answer the file is checked again, so a new entry that is kept is shown once more with the same question.

### Updating an existing pull request

To push new changes to a pull request you already opened, **just re-run the
exact same command on the same project folder**:

```bash
python ./pr_tool.py --repo <target> --path <project-path>
```

What happens under the hood:

1. The branch name is taken from the project name (which defaults to the
   project folder's name), so a second run resolves to the same branch as the
   first run.
2. The tool sees that branch already exists on your fork and switches to it
   instead of creating a new one. Commit messages change from `Add files` /
   `Add chunk N of M` to `Modify files` / `Modify chunk N of M` on subsequent
   runs.
3. Only the diff against your previous push is committed and pushed (file
   additions, modifications, and deletions are all handled). When that diff
   is split into several chunks, each chunk is pushed to a side branch named
   `pr-tool-chunks/<branch>/<your-account>-<UTC time>`. The pull request branch
   is updated once, after the last chunk, and the side branch is then deleted.
   A single chunk goes straight to the branch, and so does a branch with no
   open pull request. If the side branch cannot be deleted, the pull request
   is still updated and the tool prints the `gh` command that removes it. A
side branch left on your fork does not start a build or change the pull
request. When the next run of the tool starts a staged push, it removes the side branches of
the same project that are more than 24 hours old. A younger one may belong to
a run that is still going, so the tool lists it and asks whether to delete it.
If you answer no, it stays on the fork. When you retry after a network failure,
the retry deletes the side branch its own failed attempt left, without asking.
A leftover branch the tool cannot delete is listed with the `gh` command that
removes it, and the run goes on. If a push then fails with a name conflict,
run that command and start the tool again. If you press Ctrl+C, or the run fails and you do
not retry, the tool first removes the side branches this run made, with one
attempt each, or lists them with the `gh` command if it cannot.
4. If a pull request is already **open** for that branch, the tool simply
   **opens it in your browser** &ndash; no new PR is created.

Things to watch out for:

* **Don't rename the project folder between runs** (or, if you must, pass
  `--name <SameCamelCaseName>` explicitly). Otherwise the tool will use a
  different branch and open a **new** pull request alongside the old one.
* **If the pull request was closed or merged on GitHub**, the next run asks
  whether to keep the existing fork branch or reset it and start fresh from
  the current upstream `main`. Keeping the branch is the safe choice when you
  want to preserve its history; resetting it is useful when you want a clean
  PR without old branch history. An **open** PR is left alone and just opened
  in the browser.
* **Changing metadata on a subsequent run** &ndash; edit `metadata.json`
  directly and re-run (changes are pushed like any other file), or use
  `--override-metadata` to regenerate it interactively.

### The `.git_deepcraft` folder

While the tool runs it creates a working directory next to your project:

```
<project-path>/..
├── <ProjectName>/              <- your DEEPCRAFT&trade; Studio project
└── .git_deepcraft/
    └── <repo-key>/             <- e.g. accelerators, model-zoo-psoc
        └── <ProjectName>/      <- git metadata for this project's PR
```

This folder is the tool's separate **git directory** &mdash; it stores all of
git's bookkeeping (objects, refs, branches, remote configuration) for the
pull request, **without** placing a `.git` folder inside your project itself.
That keeps your project directory clean and avoids interfering with any
existing version control you may have there.

Each project uses `.git_deepcraft/<repo-key>/<ProjectName>/`. If you run the
tool for several projects at the same time, each keeps its own subfolder until
that run finishes.

**What happens if you delete it?**

* **After a run:** the tool removes this project's scratch folder and, when
  nothing else is using `.git_deepcraft`, removes the whole `.git_deepcraft`
  directory. The next run recreates it by cloning your fork freshly.
* **Between runs:** deleting it manually is harmless for the same reason.
* **During a run:** the current run will fail, because git can no longer find
  its metadata. Simply re-run the command &mdash; the folder will be
  recreated from scratch.
* **Your pull request is not affected.** All commits already live on GitHub
  (in your fork and on the PR). `.git_deepcraft` is purely local scratch
  space; deleting it never loses any work that has been pushed.

### Common options

| Option | Description |
| --- | --- |
| `--repo <target>` | **Required.** `accelerators` or `model-zoo-psoc` (see table above). |
| `--path <project-path>` | **Required.** Root directory of your project. |
| `--name <CamelCaseName>` | Override the project name (defaults to the directory name). Also becomes the branch name on GitHub. |
| `--title <text>` | Title (max 40 characters). When omitted, a new title starts from the folder name with spaces inserted. |
| `--description <text>` | Short description (max 100 characters). |
| `--sensor <name>` | Target sensor. Run `--help` to see the suggested list. Can be passed multiple times (e.g. `--sensor Microphone --sensor Camera`) to specify more than one sensor. |
| `--image <name>` | Image name to use directly (e.g. `Audio.webp`). Skips the tag-based auto-selection and the interactive image prompt. |
| `--tag <tag>` | Tag used to auto-pick an image. Can be passed multiple times (e.g. `--tag audio --tag "smart home"`). Skips the interactive image prompt but not the auto-selection step. Not saved to `metadata.json`. |
| `--override-metadata` | Regenerate `metadata.json` from the options above even if one already exists. |
| `--no-update` | Skip the startup check for a newer version of this tool. |
| `--verbose`, `-v` | Print every `git`/`gh` command and captured output (default is short progress lines only). |

For the complete list of options, run:

```bash
python ./pr_tool.py --help
```

### Example

Single sensor:

```bash
python ./pr_tool.py \
  --repo accelerators \
  --path C:\Projects\MyAudioClassifier \
  --title "My audio classifier" \
  --description "Detects three types of household sounds" \
  --sensor Microphone
```

With a specific image (skips the image prompt entirely):

```bash
python ./pr_tool.py \
  --repo accelerators \
  --path C:\Projects\MyMultiModalDetector \
  --title "Multi-modal detector" \
  --description "Combines audio and motion signals" \
  --sensor Microphone \
  --sensor IMU \
  --image Motion.webp
```

With tags for auto-selection (skips the image prompt, auto-picks the best
match):

```bash
python ./pr_tool.py \
  --repo accelerators \
  --path C:\Projects\MyMultiModalDetector \
  --title "Multi-modal detector" \
  --description "Combines audio and motion signals" \
  --sensor Microphone \
  --sensor IMU \
  --tag audio \
  --tag motion
```

Model Zoo for PSOC&trade;:

```bash
python ./pr_tool.py \
  --repo model-zoo-psoc \
  --path C:\Projects\ArcFace \
  --title "ArcFace" \
  --description "Face recognition model for PSOC&trade;" \
  --sensor Camera
```

## Troubleshooting

* **`git version 2.43 or newer is required`** &mdash; install / update git
  from [git-scm.com](https://git-scm.com/). On Windows, the tool will try
  `update-git-for-windows` first.
* **`GitHub CLI (gh) not found`** &mdash; make sure `gh.exe` is present in the
  `pr_tool/` folder next to `pr_tool.py`, or install the GitHub CLI from
  [cli.github.com](https://cli.github.com/) and add it to your `PATH`. At
  startup the tool prints which `gh` binary it is using.
* **`Project name "..." is not CamelCase`** &mdash; with `--repo accelerators`,
  rename the project directory (or pass `--name`) to CamelCase (e.g.
  `MyAudioClassifier`).
* **`Project name "..." is a DEEPCRAFT Studio template`** &mdash; the folder
  name is one of the projects under `_studio_templates`, such as `EmptyProject`.
  Rename it, or pass `--name` with a name for this project.
* **Invalid project name (Model Zoo)** &mdash; with `--repo model-zoo-psoc`, the
  name must be folder- and branch-safe: no spaces; use letters, digits, `.`,
  `_`, or `-`; start and end with a letter or digit (e.g. `EfficientNetV2-S`).
* **`Items {...} are missing` / `not allowed in project's root directory`**
  &mdash; adjust your project root so it matches the layout described in
  [Project layout requirements](#project-layout-requirements-repo-accelerators)
  (`--repo accelerators` only). Git and Python artefacts are excluded; see
  [Local git and Python environments](#local-git-and-python-environments).
* **Authentication issues** &mdash; the tool prefers bundled `pr_tool/gh.exe`
  (each `gh` binary keeps its own login).
  Run `gh auth status` with the same binary shown at startup. If you are logged
  in but missing permissions, the tool runs `gh auth refresh` for the
  `workflow` scope instead of asking for a full login when possible. If the
  token is invalid, run `gh auth login -h github.com` for that binary.
* **Your fork is out of sync** &mdash; the tool tries to sync your fork's
  `main` with Infineon. If that fails, it asks before deleting and recreating
  the entire fork (which would remove all other branches on that fork). It will
  also prompt to grant the `delete_repo` scope when recreation is confirmed.

By default the tool prints short progress lines, a simple progress bar while
staging/pushing, and an animated status spinner during long waits (clone,
branch switch, scanning large folders). For full command output, run with
`--verbose` (or `-v`); that prints every `git` and `gh` command and is the
first place to look when something goes wrong.
