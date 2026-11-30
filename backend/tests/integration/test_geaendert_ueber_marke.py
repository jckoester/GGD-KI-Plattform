"""Marke „über KI-Programm geändert“ (0.75, Päckchen BC, F3): Der Stundenentwurf zeigt sie, und
Speichern im Editor entfernt sie. Erfordert TEST_DATABASE_URL."""
import json

import psycopg2
import pytest

GRUPPE = 342
TEACHER1_PSEUDO = "teacher1-pseudo"


@pytest.fixture(scope="module")
def gruppe(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))
    with conn.cursor() as cur:
        cur.execute("INSERT INTO subjects (id, slug, name, sort_order) "
                    "VALUES (342, 'nwt-marke', 'NwT Marke', 0) ON CONFLICT (id) DO NOTHING")
        cur.execute("INSERT INTO groups (id, name, slug, type, subject_id) "
                    "VALUES (342, 'NwT 9 Marke', 'nwt-marke', 'teaching_group', 342) ON CONFLICT (id) DO NOTHING")
        cur.execute("INSERT INTO group_memberships (group_id, pseudonym, role_in_group, herkunft) "
                    "VALUES (342, %s, 'teacher', 'eigen') ON CONFLICT DO NOTHING", (TEACHER1_PSEUDO,))
    conn.commit()
    yield conn
    conn.close()


@pytest.mark.asyncio
async def test_marke_sichtbar_bis_zum_speichern(test_client, auth_headers, gruppe):
    h = auth_headers
    ue = (await test_client.post(f"/planning/groups/{GRUPPE}/units", headers=h,
                                 json={"titel": "Getriebe", "farbe": 0})).json()["id"]
    stunde = (await test_client.post(f"/planning/units/{ue}/lessons", headers=h,
                                     json={"titel": "Zahnräder"})).json()["id"]
    with gruppe.cursor() as cur:
        cur.execute("UPDATE context_nodes SET metadata = metadata || %s::jsonb WHERE id = %s",
                    (json.dumps({"geaendert_ueber": {"programm": "Claude", "am": "2026-12-01T09:30:00+00:00"}}), stunde))
    gruppe.commit()

    lesson = (await test_client.get(f"/planning/lessons/{stunde}", headers=h)).json()
    assert lesson["geaendert_ueber"]["programm"] == "Claude"
    resp = await test_client.patch(f"/planning/lessons/{stunde}", headers=h, json={"titel": "Zahnräder 2"})
    assert resp.status_code == 200, resp.text
    assert (await test_client.get(f"/planning/lessons/{stunde}", headers=h)).json()["geaendert_ueber"] is None
