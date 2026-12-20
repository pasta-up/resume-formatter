# resume-formatter

Turns a YAML file of resume values into formatted resumes, published as a GitHub release.

## Variants

Each top-level folder containing `.yml` files is a resume **variant** (`schema/`, `scripts/` and dot-folders excluded). `example/` is the reference variant — copy it to start a new one, e.g. `general/` or `security-focused/`.

A variant can be one file or several (e.g. `personal-info.yml`, `experience.yml`). Its files are merged in filename order into one resume, which is then validated and built:

- mappings merge key by key
- lists are concatenated (so `employment-history` can be split across files)
- the same plain value set in two files is an error

## Workflow

1. Create a branch and add or edit a variant folder.
2. Open a pull request. The **Resume** action:
   - lints the YAML (`yamllint`), merges each variant and validates it against `schema/resume.schema.json`
   - builds every variant in the default font and attaches the files to the workflow run as the `resume-files` artifact so you can preview them
3. Merge the PR. The action runs again on `main` and publishes a release tagged `<year>.<n>` (e.g. `2026.1`, `2026.2`; `n` restarts each year) containing, per variant:

| File | Description |
|---|---|
| `<variant>_<font>.odt` / `.pdf` | the resume |
| `<variant>.yml` | the variant's files merged into one |

`.odt` files are editable in LibreOffice/OpenOffice (and Word). `.pdf` files are PDF/A-2b with fonts embedded; the build fails if a font was substituted.

### Fonts

| Key | Font |
|---|---|
| `times_new_roman` | Times New Roman (default) |
| `source_code_pro` | Source Code Pro |
| `liberation_sans` | Liberation Sans (Arial-compatible) |

PR and push runs build only the default font. For another font (or `all`), run the action manually: **Actions → Resume → Run workflow**, pick the font from the dropdown. A manual run on `main` also publishes a release.

## YAML sections

| Key | Required | Contents |
|---|---|---|
| `personal-info` | yes | `name`, `email` (required); `title`, `phone`, `location`, `links[]` (`label`, `url`) |
| `professional-statement` | yes | paragraph of text |
| `technical-skills` | yes | list of `category` + `skills[]` |
| `employment-history` | yes | list of `company`, `title`, `start-date`, `end-date`; optional `location`, `highlights[]` |
| `education` | yes | list of `institution`, `degree`; optional `field`, `location`, `graduation-date` |
| `certifications` | no | list of `name`; optional `issuer`, `date` |
| `projects` | no | list of `name`, `description`; optional `url` |

Dates are quoted `"YYYY-MM"` or `"YYYY"`; `end-date` may be `Present`. Unknown keys are rejected so typos are caught.

## Run locally

Needs Python 3, LibreOffice and the fonts installed.

```sh
pip install -r requirements.txt
yamllint -c .yamllint.yml $(python scripts/validate.py --list)
python scripts/validate.py                                  # all variants
python scripts/build.py dist --verify-fonts                 # all variants, default font
python scripts/build.py dist example --font all             # one variant, every font
```

To add a font, add an entry to `FONTS` in `scripts/build.py`, add its key to the `font` dropdown in the workflow, and install it in the workflow.
