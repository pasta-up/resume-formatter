#!/usr/bin/env python3
"""Render resume variants to ODT and PDF/A.

Usage: build.py OUTDIR [VARIANT_DIR ...] [--font KEY|all] [--verify-fonts]

VARIANT_DIR defaults to every variant (see validate.py). --font defaults to
DEFAULT_FONT; pass a FONTS key, or "all". For each variant and font this writes:
  OUTDIR/<variant>.yml            the variant's files merged into one resume
  OUTDIR/<variant>_<font>.odt     editable OpenDocument (LibreOffice / OpenOffice / Word)
  OUTDIR/<variant>_<font>.pdf     PDF/A-2b with embedded fonts

email/phone references are resolved from JSON in environment variables (CI sets
these from the job's GitHub environment): RESUME_ENVIRONMENT names the environment,
RESUME_VARS holds its variables (public audience), RESUME_SECRETS its secrets
(private audience). "omit", as the YAML value or the resolved value, drops the line.

Requires LibreOffice (`soffice`) on PATH. With --verify-fonts, `pdffonts`
(poppler-utils) is used to confirm the requested font was embedded rather
than silently substituted.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yaml  # noqa: E402
from validate import CONTACT_FIELDS, audience, check, load_variant, variant_dirs  # noqa: E402

# key -> (font family, generic family, body size pt). Keep the workflow's font dropdown in sync.
DEFAULT_FONT = "times_new_roman"
FONTS = {
    "times_new_roman": ("Times New Roman", "roman", 11.0),
    "source_code_pro": ("Source Code Pro", "modern", 9.5),
    "liberation_sans": ("Liberation Sans", "swiss", 10.5),
}

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ACCENT = "#1f3a5f"
TEXT_WIDTH_IN = 7.0  # 8.5in letter minus 0.75in margins
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
PDF_FILTER = 'pdf:writer_pdf_Export:{"SelectPdfVersion":{"type":"long","value":"2"}}'


def fmt_date(value):
    if value in (None, "Present"):
        return value or ""
    year, _, month = str(value).partition("-")
    return f"{MONTHS[int(month) - 1]} {year}" if month else year


def date_range(start, end):
    return f"{fmt_date(start)} – {fmt_date(end)}"


def t(value):
    return escape(str(value))


def link(url, label):
    return f'<text:a xlink:type="simple" xlink:href={quoteattr(url)}>{t(label)}</text:a>'


def para(style, content):
    return f'<text:p text:style-name="{style}">{content}</text:p>'


def heading(title):
    return f'<text:h text:style-name="Section" text:outline-level="1">{t(title)}</text:h>'


def bullets(items):
    lis = "".join(f"<text:list-item>{para('Bullet', t(i))}</text:list-item>" for i in items)
    return f'<text:list text:style-name="Bullets">{lis}</text:list>'


def body_xml(r):
    out = []
    pi = r["personal-info"]
    out.append(para("Name", t(pi["name"])))
    if pi.get("title"):
        out.append(para("Headline", t(pi["title"])))
    contact = [link(f"mailto:{pi['email']}", pi["email"])] if pi.get("email") else []
    contact += [t(pi[k]) for k in ("phone", "location") if pi.get(k)]
    contact += [link(l["url"], l["label"]) for l in pi.get("links", [])]
    out.append(para("Contact", "  |  ".join(contact)))

    out.append(heading("Professional Summary"))
    out.append(para("Summary", t(" ".join(r["professional-statement"].split()))))

    out.append(heading("Technical Skills"))
    for s in r["technical-skills"]:
        out.append(para("Skill", f'<text:span text:style-name="Strong">{t(s["category"])}:</text:span> '
                        + t(", ".join(s["skills"]))))

    out.append(heading("Professional Experience"))
    for job in r["employment-history"]:
        out.append(para("EntryHead",
                        f'<text:span text:style-name="Strong">{t(job["title"])}</text:span>'
                        f'<text:tab/>{t(date_range(job["start-date"], job["end-date"]))}'))
        meta = job["company"] + (f", {job['location']}" if job.get("location") else "")
        out.append(para("EntryMeta", t(meta)))
        if job.get("highlights"):
            out.append(bullets(job["highlights"]))

    out.append(heading("Education"))
    for ed in r["education"]:
        degree = ed["degree"] + (f", {ed['field']}" if ed.get("field") else "")
        out.append(para("EntryHead",
                        f'<text:span text:style-name="Strong">{t(degree)}</text:span>'
                        f'<text:tab/>{t(fmt_date(ed.get("graduation-date")))}'))
        meta = ed["institution"] + (f", {ed['location']}" if ed.get("location") else "")
        out.append(para("EntryMetaLast", t(meta)))

    if r.get("certifications"):
        out.append(heading("Certifications"))
        for c in r["certifications"]:
            name = f'<text:span text:style-name="Strong">{t(c["name"])}</text:span>'
            if c.get("issuer"):
                name += f' — {t(c["issuer"])}'
            out.append(para("Line", f'{name}<text:tab/>{t(fmt_date(c.get("date")))}'))

    if r.get("projects"):
        out.append(heading("Projects"))
        for p in r["projects"]:
            name = f'<text:span text:style-name="Strong">{t(p["name"])}</text:span>'
            if p.get("url"):
                name += " — " + link(p["url"], p["url"].split("://", 1)[-1])
            out.append(para("EntryHead", name))
            out.append(para("EntryMetaLast", t(p["description"])))
    return "\n".join(out)


def resolve_contacts(data):
    """Return a copy of data with email/phone references replaced by their values
    (or removed when "omit"), and a list of errors. Never echoes resolved values."""
    aud = audience(data)
    kind, src = ("variable", "RESUME_VARS") if aud == "public" else ("secret", "RESUME_SECRETS")
    store = {k.upper(): v for k, v in json.loads(os.environ.get(src) or "{}").items()}
    job_env = os.environ.get("RESUME_ENVIRONMENT", "")
    pi = dict(data["personal-info"])
    errors = []
    for field in CONTACT_FIELDS:
        ref = pi.pop(field, "omit")
        if ref == "omit":
            continue
        env, name = ref.split(":", 1)
        if env != job_env:
            errors.append(f"personal-info/{field}: references environment '{env}', "
                          f"but RESUME_ENVIRONMENT is '{job_env}'")
            continue
        value = store.get(name.upper())
        if not value:  # GitHub can't store empty values; empty means the name wasn't found
            errors.append(f"personal-info/{field}: {aud} audience needs {kind} '{name}' "
                          f"in environment '{env}' ({src}), not found")
            continue
        value = str(value).strip()
        if value == "omit":
            continue
        if field == "email" and not EMAIL_RE.match(value):
            errors.append(f"personal-info/email: {kind} '{name}' is not an email address")
            continue
        pi[field] = value
    return {**data, "personal-info": pi}, errors


def styles_xml(size):
    def pt(scale):
        return f"{size * scale:.1f}pt"

    return f"""
  <style:default-style style:family="paragraph">
   <style:paragraph-properties fo:margin-top="0in" fo:margin-bottom="0in" fo:line-height="115%"/>
   <style:text-properties style:font-name="Body" fo:font-size="{pt(1)}" fo:language="en" fo:country="US" fo:color="#222222"/>
  </style:default-style>
  <style:style style:name="Standard" style:family="paragraph" style:class="text"/>
  <style:style style:name="Name" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:text-align="center" fo:line-height="100%"/>
   <style:text-properties fo:font-size="{pt(2.0)}" fo:font-weight="bold" fo:color="{ACCENT}"/>
  </style:style>
  <style:style style:name="Headline" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:text-align="center" fo:margin-top="0.03in"/>
   <style:text-properties fo:font-size="{pt(1.2)}"/>
  </style:style>
  <style:style style:name="Contact" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:text-align="center" fo:margin-top="0.04in"/>
   <style:text-properties fo:font-size="{pt(0.9)}"/>
  </style:style>
  <style:style style:name="Section" style:family="paragraph" style:parent-style-name="Standard" style:default-outline-level="1">
   <style:paragraph-properties fo:margin-top="0.16in" fo:margin-bottom="0.06in" fo:padding-bottom="0.02in"
     fo:border-bottom="0.75pt solid {ACCENT}" fo:keep-with-next="always"/>
   <style:text-properties fo:font-size="{pt(1.15)}" fo:font-weight="bold" fo:text-transform="uppercase"
     fo:letter-spacing="0.01in" fo:color="{ACCENT}"/>
  </style:style>
  <style:style style:name="Summary" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:text-align="start"/>
  </style:style>
  <style:style style:name="Skill" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-bottom="0.02in" fo:margin-left="0.15in" fo:text-indent="-0.15in"/>
  </style:style>
  <style:style style:name="EntryHead" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-top="0.06in" fo:keep-with-next="always">
    <style:tab-stops><style:tab-stop style:position="{TEXT_WIDTH_IN}in" style:type="right"/></style:tab-stops>
   </style:paragraph-properties>
  </style:style>
  <style:style style:name="Line" style:family="paragraph" style:parent-style-name="EntryHead">
   <style:paragraph-properties fo:margin-top="0.02in" fo:keep-with-next="auto"/>
  </style:style>
  <style:style style:name="EntryMeta" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-bottom="0.03in" fo:keep-with-next="always"/>
   <style:text-properties fo:font-style="italic"/>
  </style:style>
  <style:style style:name="EntryMetaLast" style:family="paragraph" style:parent-style-name="EntryMeta">
   <style:paragraph-properties fo:keep-with-next="auto"/>
  </style:style>
  <style:style style:name="Bullet" style:family="paragraph" style:parent-style-name="Standard">
   <style:paragraph-properties fo:margin-bottom="0.02in"/>
  </style:style>
  <style:style style:name="Strong" style:family="text">
   <style:text-properties fo:font-weight="bold"/>
  </style:style>
  <text:list-style style:name="Bullets">
   <text:list-level-style-bullet text:level="1" text:bullet-char="•">
    <style:list-level-properties text:list-level-position-and-space-mode="label-alignment">
     <style:list-level-label-alignment text:label-followed-by="listtab" text:list-tab-stop-position="0.3in"
       fo:text-indent="-0.15in" fo:margin-left="0.3in"/>
    </style:list-level-properties>
   </text:list-level-style-bullet>
  </text:list-style>"""


def fodt(r, family, generic, size):
    name = r["personal-info"]["name"]
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
 xmlns:xlink="http://www.w3.org/1999/xlink"
 xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"
 office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.text">
 <office:meta>
  <dc:title>{t(name)} – Resume</dc:title>
  <meta:initial-creator>{t(name)}</meta:initial-creator>
 </office:meta>
 <office:font-face-decls>
  <style:font-face style:name="Body" svg:font-family={quoteattr(f"'{family}'")} style:font-family-generic="{generic}"/>
 </office:font-face-decls>
 <office:styles>{styles_xml(size)}
 </office:styles>
 <office:automatic-styles>
  <style:page-layout style:name="pm1">
   <style:page-layout-properties fo:page-width="8.5in" fo:page-height="11in" style:print-orientation="portrait"
     fo:margin-top="0.6in" fo:margin-bottom="0.6in" fo:margin-left="0.75in" fo:margin-right="0.75in"/>
  </style:page-layout>
 </office:automatic-styles>
 <office:master-styles>
  <style:master-page style:name="Standard" style:page-layout-name="pm1"/>
 </office:master-styles>
 <office:body>
  <office:text>
{body_xml(r)}
  </office:text>
 </office:body>
</office:document>
"""


def soffice(profile, fmt, outdir, inputs):
    cmd = ["soffice", f"-env:UserInstallation={profile.as_uri()}", "--headless",
           "--convert-to", fmt, "--outdir", str(outdir), *map(str, inputs)]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def verify_fonts(pdf, family):
    listing = subprocess.run(["pdffonts", str(pdf)], check=True, capture_output=True, text=True).stdout
    want = re.sub(r"\s+", "", family).lower()
    if want not in re.sub(r"\s+", "", listing).lower():
        raise SystemExit(f"{pdf.name}: font '{family}' was not embedded (substituted?):\n{listing}")
    print(f"  verified {family} embedded in {pdf.name}")


def parse_args(argv):
    """Return (outdir, variant dirs, font keys, verify) or raise SystemExit with usage."""
    font, verify, pos = DEFAULT_FONT, False, []
    it = iter(argv)
    for a in it:
        if a == "--font":
            font = next(it, None)
        elif a == "--verify-fonts":
            verify = True
        elif a.startswith("--"):
            raise SystemExit(f"unknown option {a}\n{__doc__}")
        else:
            pos.append(a)
    if not pos:
        raise SystemExit(__doc__)
    if font != "all" and font not in FONTS:
        raise SystemExit(f"unknown font {font!r}; choose one of: all, {', '.join(FONTS)}")
    keys = list(FONTS) if font == "all" else [font]
    return Path(pos[0]), [Path(d) for d in pos[1:]] or variant_dirs(), keys, verify


def main(argv):
    outdir, dirs, keys, verify = parse_args(argv)
    if not dirs:
        print("no variant directories found", file=sys.stderr)
        return 1
    variants = {}
    for d in dirs:
        data, errors = load_variant(d)
        errors = errors or check(data)
        if errors:
            print(f"{d.name} is invalid:\n  - " + "\n  - ".join(errors), file=sys.stderr)
            return 1
        resolved, errors = resolve_contacts(data)
        if errors:
            print(f"{d.name}: cannot resolve contact info:\n  - " + "\n  - ".join(errors), file=sys.stderr)
            return 1
        variants[d.name] = (data, resolved)
    if not shutil.which("soffice"):
        print("soffice (LibreOffice) not found on PATH", file=sys.stderr)
        return 1

    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sources = []
        for name, (data, resolved) in variants.items():
            # The merged YAML keeps the references, never the resolved values.
            (outdir / f"{name}.yml").write_text(
                yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000), encoding="utf-8")
            for key in keys:
                family, generic, size = FONTS[key]
                f = tmp / f"{name}_{key}.fodt"
                f.write_text(fodt(resolved, family, generic, size), encoding="utf-8")
                sources.append(f)
        profile = tmp / "lo-profile"  # isolated profile: works even if LibreOffice is already open
        soffice(profile, "odt", outdir, sources)
        soffice(profile, PDF_FILTER, outdir, sources)

    for name in variants:
        for key in keys:
            for ext in ("odt", "pdf"):
                out = outdir / f"{name}_{key}.{ext}"
                if not out.is_file() or out.stat().st_size == 0:
                    raise SystemExit(f"expected output missing: {out}")
                print(f"built {out}")
            if verify:
                verify_fonts(outdir / f"{name}_{key}.pdf", FONTS[key][0])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
