/**
 * Name, wenn die Schule keinen setzt (`PUBLIC_SCHOOL_NAME`): der Name der Software. Gleich
 * `VORGABE_NAME` in `backend/app/context/hilfe.py` und `site_name` in `site/mkdocs.yml` —
 * `backend/tests/unit/test_vorgabename.py` hält das fest.
 */
export const VORGABE_NAME = 'GGD-KI-Plattform'

export const branding = {
  name: import.meta.env.PUBLIC_SCHOOL_NAME || VORGABE_NAME,
  logo_url_light: import.meta.env.PUBLIC_SCHOOL_LOGO_URL_LIGHT
                  || import.meta.env.PUBLIC_SCHOOL_LOGO_URL
                  || null,
  logo_url_dark:  import.meta.env.PUBLIC_SCHOOL_LOGO_URL_DARK
                  || import.meta.env.PUBLIC_SCHOOL_LOGO_URL
                  || null,
};
