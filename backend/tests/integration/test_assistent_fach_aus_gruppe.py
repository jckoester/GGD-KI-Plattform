"""Fach aus der Gruppe (0.27, Plan Schritt 4, F2 a).

Bei Gruppen-Scope setzt der Server das Fach der Gruppe und überschreibt eine Eingabe — beim
Anlegen und beim Ändern. Eine Gruppe ohne Fach (AG) lässt die Eingabe stehen; ohne
Gruppen-Scope gilt sie ohnehin. Erfordert TEST_DATABASE_URL.
"""
import pytest
import pytest_asyncio
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Assistant, Group, GroupMembership, Subject

pytestmark = pytest.mark.asyncio

PRAEFIX = "FAG "


@pytest_asyncio.fixture
async def bestand(async_engine):
    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with fabrik() as db:
        chemie = Subject(slug="fag-chemie", name="FAG Chemie")
        deutsch = Subject(slug="fag-deutsch", name="FAG Deutsch")
        db.add_all([chemie, deutsch])
        await db.flush()
        gruppe = Group(name="FAG 8c Chemie", slug="fag-8c-chemie", type="teaching_group", subject_id=chemie.id)
        ag = Group(name="FAG Robotik-AG", slug="fag-robotik", type="activity_group")
        db.add_all([gruppe, ag])
        await db.commit()
        werte = {"chemie": chemie.id, "deutsch": deutsch.id, "gruppe": gruppe.id, "ag": ag.id}
    yield werte
    async with fabrik() as db:
        await db.execute(sa.delete(Assistant).where(Assistant.name.like(f"{PRAEFIX}%")))
        await db.execute(sa.delete(GroupMembership).where(GroupMembership.group_id.in_([werte["gruppe"], werte["ag"]])))
        await db.execute(sa.delete(Group).where(Group.slug.like("fag-%")))
        await db.execute(sa.delete(Subject).where(Subject.slug.like("fag-%")))
        await db.commit()


async def _anlegen(client, headers, **mehr):
    resp = await client.post("/assistants", json={
        "name": PRAEFIX + "A", "system_prompt": "P", "audience": "student", **mehr,
    }, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_anlegen_nimmt_das_fach_der_gruppe(test_client, auth_headers, bestand):
    a = await _anlegen(test_client, auth_headers, scope="teaching_group",
                       scope_group_id=bestand["gruppe"], subject_id=bestand["deutsch"])
    assert a["subject_id"] == bestand["chemie"]


async def test_aendern_ueberschreibt_ein_abweichendes_fach(test_client, auth_headers, bestand):
    a = await _anlegen(test_client, auth_headers, subject_id=bestand["deutsch"])
    assert a["subject_id"] == bestand["deutsch"]          # privat: die Eingabe gilt
    resp = await test_client.patch(f"/assistants/{a['id']}", json={
        "scope": "teaching_group", "scope_group_id": bestand["gruppe"]}, headers=auth_headers)
    assert resp.json()["subject_id"] == bestand["chemie"]
    resp = await test_client.patch(f"/assistants/{a['id']}", json={"subject_id": bestand["deutsch"]},
                                   headers=auth_headers)
    assert resp.json()["subject_id"] == bestand["chemie"]


async def test_gruppe_ohne_fach_laesst_die_eingabe_stehen(test_client, auth_headers, bestand):
    a = await _anlegen(test_client, auth_headers, scope="activity_group",
                       scope_group_id=bestand["ag"], subject_id=bestand["deutsch"])
    assert a["subject_id"] == bestand["deutsch"]


async def test_liste_nennt_die_gruppe(test_client, auth_headers, bestand, async_engine):
    """Die Gruppenseite zeigt nur Assistenten, deren `scope_group_id` die Gruppe ist
    (`assistentenDerGruppe`, `lib/gruppenseite.js`). Bis 09.12.2026 fehlte das Feld in der Liste
    `GET /assistants` — ein Assistent für eine Unterrichtsgruppe erschien auf ihrer Seite nie."""
    a = await _anlegen(test_client, auth_headers, scope="teaching_group", scope_group_id=bestand["gruppe"])
    # Sichtbar ist er Mitgliedern der Gruppe, und erst, wenn er aktiv ist.
    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with fabrik() as db:
        db.add(GroupMembership(group_id=bestand["gruppe"], pseudonym="teacher1-pseudo", role_in_group="teacher",
                               herkunft="eigen"))
        await db.execute(sa.update(Assistant).where(Assistant.id == a["id"]).values(status="active"))
        await db.commit()
    resp = await test_client.get("/assistants", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    eintrag = next(x for x in resp.json()["items"] if x["id"] == a["id"])
    assert eintrag["scope_group_id"] == bestand["gruppe"]
