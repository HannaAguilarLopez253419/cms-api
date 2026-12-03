import html as html_lib
import re
from datetime import datetime, timezone
from typing import Optional

HEAD_SNIPPET = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
    '<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;500;600;700&display=swap" rel="stylesheet">\n'
    '<link rel="stylesheet" href="../css/post.css" data-cms-post-css>'
)

BODY_OPEN_RE = re.compile(r"<body\b[^>]*>", re.IGNORECASE)
HEAD_CLOSE_RE = re.compile(r"</head>", re.IGNORECASE)
BODY_CLOSE_RE = re.compile(r"</body>", re.IGNORECASE)


ALLOWED_THEMES = {"lavanda", "oceano", "nocturno", "editorial"}


def decorate_post_html(
    html: str,
    site,
    landing_url: Optional[str],
    theme: Optional[str] = None,
) -> str:
    """Inyecta CSS, nav, tema y footer del blog en el HTML compilado por Quarto de forma idempotente."""
    site_name = html_lib.escape(getattr(site, "name", None) or "Mi Blog", quote=True)
    safe_landing = html_lib.escape(landing_url.strip(), quote=True) if landing_url else ""
    year = datetime.now(timezone.utc).year
    safe_theme = theme if theme in ALLOWED_THEMES else None

    result = html

    # 0. Aplicar tema visual en <body> si corresponde
    if safe_theme:
        m_body_theme = BODY_OPEN_RE.search(result)
        if m_body_theme:
            open_tag = m_body_theme.group(0)
            if "data-cms-theme=" in open_tag:
                new_tag = re.sub(r'data-cms-theme="[^"]*"', f'data-cms-theme="{safe_theme}"', open_tag)
            else:
                new_tag = open_tag[:-1] + f' data-cms-theme="{safe_theme}">'
            result = result[: m_body_theme.start()] + new_tag + result[m_body_theme.end() :]

    # 1. CSS y fuente en </head>
    if "data-cms-post-css" not in result:
        if HEAD_CLOSE_RE.search(result):
            result = HEAD_CLOSE_RE.sub(lambda m: f"{HEAD_SNIPPET}\n{m.group(0)}", result, count=1)
        else:
            result = f"{HEAD_SNIPPET}\n{result}"

    # 2. Nav al inicio de <body>
    if "data-cms-nav" not in result:
        landing_nav_link = f'<a href="{safe_landing}">Landing</a>' if safe_landing else ""
        landing_nav_cta = f'<a href="{safe_landing}" class="cms-post-cta">Ir a mi landing</a>' if safe_landing else ""
        nav_html = (
            '<header class="cms-post-nav" data-cms-nav>\n'
            f'  <a href="../" class="cms-post-brand">{site_name}</a>\n'
            '  <nav class="cms-post-links" aria-label="Navegación principal">\n'
            f'    {landing_nav_link}\n'
            '    <a href="../" class="active">Blog</a>\n'
            '  </nav>\n'
            f'  {landing_nav_cta}\n'
            '</header>'
        )
        m_body = BODY_OPEN_RE.search(result)
        if m_body:
            idx = m_body.end()
            result = result[:idx] + "\n" + nav_html + result[idx:]
        else:
            result = nav_html + "\n" + result

    # 3. Footer antes de </body>
    if "data-cms-footer" not in result:
        landing_footer_link = f'<a href="{safe_landing}">Landing</a>' if safe_landing else ""
        landing_footer_cta = (
            f'<a href="{safe_landing}" class="cms-post-footer-cta">Visita mi landing →</a>'
            if safe_landing
            else ""
        )
        footer_html = (
            '<footer class="cms-post-footer" data-cms-footer>\n'
            '  <div class="cms-post-footer-top">\n'
            '    <div>\n'
            f'      <div class="cms-post-brand" style="color:#fff;">{site_name}</div>\n'
            '      <div class="cms-post-footer-links">\n'
            f'        {landing_footer_link}\n'
            '        <a href="../">Blog</a>\n'
            '      </div>\n'
            '    </div>\n'
            f'    {landing_footer_cta}\n'
            '  </div>\n'
            f'  <div class="cms-post-footer-bottom">© {year} {site_name}</div>\n'
            '</footer>'
        )
        if BODY_CLOSE_RE.search(result):
            result = BODY_CLOSE_RE.sub(lambda m: f"{footer_html}\n{m.group(0)}", result, count=1)
        else:
            result = f"{result}\n{footer_html}"

    return result
