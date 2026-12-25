# resume-formatter

Turns a YAML file of resume values into formatted resumes, published as a GitHub release.

## Variants

Each folder in `resume-inputs/` containing `.yml` files is a resume **variant** (dot-folders excluded). `resume-inputs/example/` is the reference variant — copy it to start a new one, e.g. `resume-inputs/general/` or `resume-inputs/security-focused/`.

A variant can be one file or several (e.g. `personal-info.yml`, `experience.yml`). Its files are merged in filename order into one resume, which is then validated and built:

- mappings merge key by key
- lists are concatenated (so `employment-history` can be split across files)
- the same plain value set in two files is an error

## Contact info and audience

Email and phone never live in the YAML. Instead, `personal-info` holds references to [GitHub environment](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-deployments/managing-environments-for-deployment) values, chosen by `audience`:

| `audience` | Values come from | Published |
|---|---|---|
| `public` (default when missing) | environment **variables** | workflow artifact on PRs, GitHub release on `main` |
| `private` | environment **secrets** | built only — never uploaded (distribution TBD) |

```yaml
personal-info:
  audience: private
  email: paul_default:private_email   # <environment>:<secret or variable name>
  phone: omit                         # leave the line out
```

- A reference is `<environment>:<name>`. Both fields in a variant must use the same environment; the variant's build job runs in it.
- `omit`, either as the YAML value or as the stored variable/secret value, drops that line from the resume.
- `email` is required (a reference or `omit`); `phone` is optional.
- Set values with `gh variable set PUBLIC_EMAIL --env paul_default --body ...` or `gh secret set PRIVATE_EMAIL --env paul_default`. The `example` variant reads `PUBLIC_EMAIL` / `PUBLIC_PHONE` from the `example` environment.
- The merged `<variant>.yml` keeps the references, never the resolved values.

## Workflow

1. Create a branch and add or edit a variant folder in `resume-inputs/`.
2. Open a pull request. The **Resume** action:
   - lints the YAML (`yamllint`), merges each variant and validates it against `schema/resume.schema.json`
   - builds each variant in its own job, in the default font, and attaches public variants to the workflow run as `resume-<variant>` artifacts so you can preview them
3. Merge the PR. The action runs again on `main` and, if any variant is public, publishes a release of the public variants tagged `v<year>.<n>` (e.g. `v2026.2`, `v2026.3`; `n` restarts each year) containing, per variant:

| File | Description |
|---|---|
| `<variant>_<font>.odt` / `.pdf` | the resume |
| `<variant>.yml` | the variant's files merged into one |

`.odt` files are editable in LibreOffice/OpenOffice (and Word). `.pdf` files are PDF/A-2b with fonts embedded; the build fails if a font was substituted.

### Package registry (PDFs and YAML)

The same run pushes each public variant's PDFs and the merged `<variant>.yml` they were built from to GitHub Packages, one package per variant folder, tagged with the version and `latest`. A tag always holds a matching PDF and YAML, and is the same version as the GitHub release:

```
ghcr.io/pasta-up/formatted-resumes/<variant>:v2026.2
ghcr.io/pasta-up/formatted-resumes/<variant>:latest
```

All of them are linked to this repo and listed in its **Packages** sidebar. Other repos or services can pull by tag:

```sh
oras pull ghcr.io/pasta-up/formatted-resumes/example:latest            # into the current dir
oras pull ghcr.io/pasta-up/formatted-resumes/example:v2026.2 -o out/   # a pinned version
```

Without ORAS, plain HTTP works too (public package, anonymous token):

```sh
img=pasta-up/formatted-resumes/example tag=latest file=example_times_new_roman.pdf
token=$(curl -s "https://ghcr.io/token?scope=repository:$img:pull" | jq -r .token)
digest=$(curl -s -H "Authorization: Bearer $token" \
  -H "Accept: application/vnd.oci.image.manifest.v1+json" \
  "https://ghcr.io/v2/$img/manifests/$tag" \
  | jq -r --arg f "$file" '.layers[] | select(.annotations["org.opencontainers.image.title"]==$f) | .digest')
curl -sL -H "Authorization: Bearer $token" "https://ghcr.io/v2/$img/blobs/$digest" -o "$file"
```

Set `file=example.yml` to fetch the YAML instead.

In a GitHub workflow, use `oras-project/setup-oras` then `oras pull`. PDF names are `<variant>_<font>.pdf` (media type `application/pdf`); the YAML is `<variant>.yml` (`application/yaml`). Package names are the variant folder name in lowercase.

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
| `personal-info` | yes | `name`, `email` (required); `audience`, `title`, `phone`, `location`, `links[]` (`label`, `url`) — see [Contact info](#contact-info-and-audience) |
| `professional-statement` | yes | paragraph of text |
| `technical-skills` | yes | list of `category` + `skills[]` |
| `employment-history` | yes | list of `company`, `title`, `start-date`, `end-date`; optional `location`, `highlights[]` |
| `education` | yes | list of `institution`, `degree`; optional `field`, `location`, `graduation-date` |
| `certifications` | no | list of `name`; optional `issuer`, `date` |
| `projects` | no | list of `name`, `description`; optional `url` |

Dates are quoted `"YYYY-MM"` or `"YYYY"`; `end-date` may be `Present`. Unknown keys are rejected so typos are caught.

## Run locally

Needs Python 3, LibreOffice and the fonts installed. Contact references resolve from JSON in `RESUME_VARS` (public) or `RESUME_SECRETS` (private), checked against `RESUME_ENVIRONMENT`.

```sh
pip install -r requirements.txt
yamllint -c .yamllint.yml $(python scripts/validate.py --list)
python scripts/validate.py                                  # all variants
export RESUME_ENVIRONMENT=example RESUME_VARS='{"PUBLIC_EMAIL":"me@example.com","PUBLIC_PHONE":"omit"}'
python scripts/build.py dist --verify-fonts                 # all variants, default font
python scripts/build.py dist resume-inputs/example --font all  # one variant, every font
```

To add a font, add an entry to `FONTS` in `scripts/build.py`, add its key to the `font` dropdown in the workflow, and install it in the workflow.
