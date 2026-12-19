# resume-formatter

Turns a YAML file of resume values into formatted resumes, published as a GitHub release.

## Workflow

1. Create a branch and add `intake/resume-values.yml` (start by copying `intake/example.yml`).
2. Open a pull request. The **Resume** action:
   - lints the YAML (`yamllint`) and validates its structure against `schema/resume.schema.json`
   - builds every font variant and attaches them to the workflow run as the `resume-files` artifact so you can preview them
3. Merge the PR. The action runs again on `main` and publishes a release containing:

| File | Description |
|---|---|
| `resume_times_new_roman.odt` / `.pdf` | Times New Roman |
| `resume_source_code_pro.odt` / `.pdf` | Source Code Pro |
| `resume_liberation_sans.odt` / `.pdf` | Liberation Sans (Arial-compatible) |

`.odt` files are editable in LibreOffice/OpenOffice (and Word). `.pdf` files are PDF/A-2b with fonts embedded; the build fails if a font was substituted.

If `intake/resume-values.yml` is missing, the action builds from `intake/example.yml`.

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
yamllint -c .yamllint.yml intake/
python scripts/validate.py intake/*.yml
python scripts/build.py intake/example.yml dist --verify-fonts
```

To add a font variant, add an entry to `FONTS` in `scripts/build.py` and install that font in the workflow.
