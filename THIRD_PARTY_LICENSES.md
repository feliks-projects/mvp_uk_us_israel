# Third-party resources

No third-party frontend assets, external fonts, icon libraries, images, UI kits, or templates are bundled. The interface uses original CSS geometry, standard browser controls, and the user's installed system sans-serif fonts; no font files are copied or distributed. The reference images were used for visual direction only and are not included.

| Resource | Source / official license | Use and obligations |
|---|---|---|
| CPython standard library | https://docs.python.org/3.13/license.html — PSF License Version 2 and included component notices | Runtime supplied separately by user; no CPython binaries or source distributed here. Preserve all applicable notices if redistributing Python. |
| SQLite | https://www.sqlite.org/copyright.html — public domain dedication | SQLite is supplied by the Python installation, not bundled; see official copyright statement. |
| IANA time-zone data | https://www.iana.org/time-zones — public domain for the code and data per the distribution's LICENSE, except noted files | Used through the system's installed database; no copy included. |
| Playwright (optional dev-only) | https://github.com/microsoft/playwright-python/blob/main/LICENSE — Apache-2.0 | Optional browser test runner, not bundled. Preserve license and notices when redistributing. |
| pyee (optional dev-only) | https://github.com/jfhbrook/pyee/blob/main/LICENSE — MIT | Playwright dependency, not bundled. Preserve copyright and license if redistributing. |
| greenlet (optional dev-only) | https://github.com/python-greenlet/greenlet/blob/master/LICENSE — MIT and PSF notices as applicable | Playwright dependency, not bundled. Preserve notices if redistributing. |
| typing_extensions (optional dev-only) | https://github.com/python/typing_extensions/blob/main/LICENSE — PSF License | Optional transitive dependency, not bundled. Preserve license if redistributing. |
| Chromium (optional dev-only) | https://chromium.googlesource.com/chromium/src/+/main/LICENSE — BSD-style and third-party notices | Separately installed browser, not bundled. Preserve its applicable notices if redistributing. |

Python and SQLite official licensing sources were checked. Other links document optional development/system components; review the licenses of installed versions and their transitive components before redistribution. None are required to be redistributed with this archive. No trademark clearance for the temporary product name was performed.

| PostgreSQL adapter | https://pypi.org/project/psycopg/3.2.13/ and https://pypi.org/project/psycopg-binary/3.2.13/ — LGPL-3.0-only | Installed as separate dependencies; not bundled in ZIP. Retain applicable license notices and comply with LGPL if redistributing binaries. |
| PostgreSQL | https://www.postgresql.org/about/licence/ — PostgreSQL License | External database service; no server binaries bundled. |

Vercel and Neon are optional hosted services with their own terms, not bundled assets. No paid services activated.
