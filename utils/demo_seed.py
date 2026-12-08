"""Hulpprogramma voor het initialiseren, seeden en refreshen van de 'Demo' organisatie.

Zorgt voor een representatieve demonstratie-omgeving voor kandidaat-gemeenten
met realistische consultaties, agenda-items, evaluaties, deelnemers en gebruikers.
"""
import os
import secrets
from datetime import datetime, date, timedelta, timezone
from werkzeug.security import generate_password_hash
from extensions import db
from models.organisatie import Organisatie, UserOrganisatie
from models.user import User
from models.group import Group, UserGroup
from models.constants import (
    ROLE_BEHEERDER, ROLE_MEDEWERKER, ROLE_LEZER
)
from models.digidokter import Digidokter
from models.activity_type import ActivityType
from models.location import Location
from models.device import Device
from models.age_category import AgeCategory
from models.herkomst import Herkomst
from models.gender_identity import GenderIdentity
from models.resultaat import Resultaat
from models.agenda import AgendaItem, AgendaItemLock, agenda_digidokters, agenda_item_deelnemers
from models.deelnemer import Deelnemer
from models.registration import Registration
from models.question_category import QuestionCategory
from models.question_classification import QuestionClassification
from models.evaluation import (
    EvaluationForm, EvaluationQuestion, EvaluationResponse, EvaluationInvitation
)
from models.document import Document, Folder
from models.feedback import FeedbackItem, FeedbackVote, FeedbackComment
from models.audit import AuditLog
from utils.tenant import seed_organisatie_defaults
from utils.ai_classifier import seed_standaard_categorieen


DEMO_USERS_CONFIG = [
    {
        "naam": "Demo Lezer",
        "email": "lezer@example.com",
        "groep": "Lezers",
        "rol": ROLE_LEZER,
        "random_password": False
    },
    {
        "naam": "Demo Medewerker",
        "email": "medewerker@example.com",
        "groep": "Medewerkers",
        "rol": ROLE_MEDEWERKER,
        "random_password": False
    },
    {
        "naam": "Demo Beheerder",
        "email": "beheerder@example.com",
        "groep": "Beheerders",
        "rol": ROLE_BEHEERDER,
        "random_password": False
    },
    {
        "naam": "Sophie Martens",
        "email": "sophie.martens@example.com",
        "groep": "Medewerkers",
        "rol": ROLE_MEDEWERKER,
        "random_password": True
    },
    {
        "naam": "Luc De Backer",
        "email": "luc.debacker@example.com",
        "groep": "Medewerkers",
        "rol": ROLE_MEDEWERKER,
        "random_password": True
    },
    {
        "naam": "Katrien Peeters",
        "email": "katrien.peeters@example.com",
        "groep": "Medewerkers",
        "rol": ROLE_MEDEWERKER,
        "random_password": True
    }
]


def get_or_create_demo_organisation():
    """Haal de Demo-organisatie op of maak deze aan indien niet aanwezig."""
    org = Organisatie.query.filter_by(slug='demo').first()
    if not org:
        org = Organisatie(
            naam='Demo',
            slug='demo',
            actief=True,
            is_demo=True
        )
        db.session.add(org)
        db.session.commit()
    elif not org.is_demo:
        org.is_demo = True
        db.session.commit()
    return org


def clean_demo_organisation_data(org_id: int):
    """Verwijder alle transactiegegevens en stamgegevens van de demo-organisatie."""
    # 1. Evaluatiedata
    EvaluationResponse.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    agenda_items = AgendaItem.query.filter_by(organisatie_id=org_id).all()
    agenda_ids = [item.id for item in agenda_items]
    if agenda_ids:
        EvaluationInvitation.query.filter(EvaluationInvitation.agenda_item_id.in_(agenda_ids)).delete(synchronize_session=False)
        db.session.execute(
            agenda_digidokters.delete().where(agenda_digidokters.c.agenda_item_id.in_(agenda_ids))
        )
        db.session.execute(
            agenda_item_deelnemers.delete().where(agenda_item_deelnemers.c.agenda_item_id.in_(agenda_ids))
        )
        AgendaItemLock.query.filter(AgendaItemLock.agenda_item_id.in_(agenda_ids)).delete(synchronize_session=False)

    AgendaItem.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 2. Deelnemers
    Deelnemer.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 3. Registraties & Classificaties
    registrations = Registration.query.filter_by(organisatie_id=org_id).all()
    reg_ids = [r.id for r in registrations]
    if reg_ids:
        QuestionClassification.query.filter(QuestionClassification.registration_id.in_(reg_ids)).delete(synchronize_session=False)
    Registration.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 4. Documenten & Mappen
    Document.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    folders = Folder.query.filter_by(organisatie_id=org_id).all()
    for f in folders:
        f.parent_id = None
    db.session.flush()
    Folder.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 5. Feedback
    fb_items = FeedbackItem.query.filter_by(organisatie_id=org_id).all()
    fb_ids = [f.id for f in fb_items]
    if fb_ids:
        FeedbackVote.query.filter(FeedbackVote.feedback_id.in_(fb_ids)).delete(synchronize_session=False)
        FeedbackComment.query.filter(FeedbackComment.feedback_id.in_(fb_ids)).delete(synchronize_session=False)
    FeedbackItem.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 6. Audit logs
    AuditLog.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 7. Evaluatieformulieren & Vragen
    forms = EvaluationForm.query.filter_by(organisatie_id=org_id).all()
    form_ids = [f.id for f in forms]
    if form_ids:
        EvaluationQuestion.query.filter(EvaluationQuestion.form_id.in_(form_ids)).delete(synchronize_session=False)
    EvaluationForm.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 8. Stamgegevens wissen om ze vers uit Sjabloon te kunnen herstellen
    Digidokter.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    ActivityType.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    Location.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    Device.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    AgeCategory.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    Herkomst.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    GenderIdentity.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    Resultaat.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    # 9. Gebruikerskoppelingen opkuisen voor demo
    # We verwijderen UserGroup koppelingen voor demo groepen
    demo_group_ids = [g.id for g in Group.query.filter_by(organisatie_id=org_id).all()]
    if demo_group_ids:
        UserGroup.query.filter(UserGroup.groep_id.in_(demo_group_ids)).delete(synchronize_session=False)
    Group.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)

    db.session.commit()


def seed_demo_users(org_id: int):
    """Zorg voor de 3 standaard demo gebruikers met paswoord 'digidokters' en de juiste groepen."""
    demo_password = os.getenv("DEMO_PASSWORD")
    if not demo_password:
        raise RuntimeError("Omgevingsvariabele DEMO_PASSWORD is niet ingesteld")
    password_hash = generate_password_hash(os.getenv("DEMO_PASSWORD"))
    users = {}

    for u_cfg in DEMO_USERS_CONFIG:
        email = u_cfg["email"]
        naam = u_cfg["naam"]
        rol = u_cfg["rol"]
        groep_naam = u_cfg["groep"]
        user_pw_hash = generate_password_hash(secrets.token_urlsafe(24)) if u_cfg.get("random_password") else password_hash

        user = User.query.filter(db.func.lower(User.email) == email.lower()).first()
        if not user:
            # Check of naam toevallig bestaat
            user_by_name = User.query.filter_by(naam=naam).first()
            if user_by_name:
                user = user_by_name
                user.email = email
            else:
                user = User(
                    naam=naam,
                    email=email,
                    wachtwoord_hash=user_pw_hash,
                    rol=rol,
                    actief=True,
                    moet_wachtwoord_wijzigen=False
                )
                db.session.add(user)
                db.session.flush()

        # Update vaste eigenschappen
        user.wachtwoord_hash = user_pw_hash
        user.moet_wachtwoord_wijzigen = False
        user.actief = True
        user.rol = rol

        # Koppeling met organisatie Demo
        uo = UserOrganisatie.query.filter_by(user_id=user.id, organisatie_id=org_id).first()
        if not uo:
            uo = UserOrganisatie(
                user_id=user.id,
                organisatie_id=org_id,
                rol=rol,
                actief=True
            )
            db.session.add(uo)
        else:
            uo.rol = rol
            uo.actief = True

        # Groepskoppeling
        grp = Group.query.filter_by(organisatie_id=org_id, naam=groep_naam).first()
        if grp:
            ug = UserGroup.query.filter_by(user_id=user.id, groep_id=grp.id).first()
            if not ug:
                db.session.add(UserGroup(user_id=user.id, groep_id=grp.id))

        users[email] = user

    db.session.commit()
    return users


def seed_demo_data(org_id: int, demo_users: dict):
    """Genereer een complete, realistische set voorbeeldtransacties voor de Demo organisatie."""
    seed_standaard_categorieen()

    # 1. Zorg voor herkenbare vrijwilligers (Digidokters) - elke digidokter is gekoppeld aan een gebruiker
    Digidokter.query.filter_by(organisatie_id=org_id).delete(synchronize_session=False)
    db.session.flush()

    medewerker_user = demo_users.get("medewerker@example.com")
    beheerder_user = demo_users.get("beheerder@example.com")
    sophie_user = demo_users.get("sophie.martens@example.com")
    luc_user = demo_users.get("luc.debacker@example.com")
    katrien_user = demo_users.get("katrien.peeters@example.com")

    vrijwilligers_namen = [
        ("Demo Beheerder", beheerder_user.id if beheerder_user else None),
        ("Demo Medewerker", medewerker_user.id if medewerker_user else None),
        ("Sophie Martens", sophie_user.id if sophie_user else None),
        ("Luc De Backer", luc_user.id if luc_user else None),
        ("Katrien Peeters", katrien_user.id if katrien_user else None)
    ]
    digidokters = []
    for i, (v_naam, u_id) in enumerate(vrijwilligers_namen):
        dd = Digidokter.query.filter_by(organisatie_id=org_id, naam=v_naam).first()
        if not dd:
            dd = Digidokter(
                naam=v_naam,
                actief=True,
                volgorde=i,
                organisatie_id=org_id,
                user_id=u_id
            )
            db.session.add(dd)
        else:
            dd.user_id = u_id
            dd.actief = True
        digidokters.append(dd)
    db.session.commit()

    # 2. Haal stamgegevens op
    locaties = Location.query.filter_by(organisatie_id=org_id, actief=True).order_by(Location.volgorde).all()
    if not locaties:
        locaties = [
            Location(naam="Hoofdbibliotheek", actief=True, volgorde=0, gebruikt_voor_consultaties=True, organisatie_id=org_id),
            Location(naam="Sociaal Huis", actief=True, volgorde=1, gebruikt_voor_consultaties=True, organisatie_id=org_id),
            Location(naam="Lokaal Dienstencentrum", actief=True, volgorde=2, gebruikt_voor_consultaties=False, organisatie_id=org_id)
        ]
        db.session.add_all(locaties)
        db.session.commit()

    loc_bib = next((l for l in locaties if "bib" in l.naam.lower()), locaties[0])
    loc_soc = next((l for l in locaties if "sociaal" in l.naam.lower()), locaties[min(1, len(locaties)-1)])
    loc_ldc = next((l for l in locaties if "dienstencentrum" in l.naam.lower()), locaties[-1])

    # Zorg dat activiteitstypes kloppen
    act_types = ActivityType.query.filter_by(organisatie_id=org_id, actief=True).all()
    type_spreekuur = next((at for at in act_types if "digidokter" in at.naam.lower() or "spreekuur" in at.naam.lower()), None)
    if not type_spreekuur:
        type_spreekuur = ActivityType(naam="Digidokters Spreekuur", actief=True, kleur="#0d6efd", volgorde=0, organisatie_id=org_id)
        db.session.add(type_spreekuur)

    type_digicafe = next((at for at in act_types if "café" in at.naam.lower() or "cafe" in at.naam.lower()), None)
    if not type_digicafe:
        type_digicafe = ActivityType(naam="Digicafé", actief=True, heeft_evaluatie=True, kleur="#198754", volgorde=1, organisatie_id=org_id)
        db.session.add(type_digicafe)
    else:
        type_digicafe.heeft_evaluatie = True

    type_workshop = next((at for at in act_types if "workshop" in at.naam.lower()), None)
    if not type_workshop:
        type_workshop = ActivityType(
            naam="Workshop Smartphone & Tablet",
            actief=True,
            heeft_evaluatie=True,
            registreer_deelnemers=True,
            kleur="#6f42c1",
            volgorde=2,
            organisatie_id=org_id
        )
        db.session.add(type_workshop)
    else:
        type_workshop.registreer_deelnemers = True
        type_workshop.heeft_evaluatie = True

    db.session.commit()

    # 3. Deelnemers (voor activiteiten met registratie)
    leeftijden = AgeCategory.query.filter_by(organisatie_id=org_id, actief=True).order_by(AgeCategory.volgorde).all()
    toestellen = Device.query.filter_by(organisatie_id=org_id, actief=True).order_by(Device.volgorde).all()

    age_60_plus = next((a for a in leeftijden if "60" in a.naam), leeftijden[-1] if leeftijden else None)
    age_31_60 = next((a for a in leeftijden if "31" in a.naam or "30" in a.naam), leeftijden[0] if leeftijden else None)
    age_18_30 = next((a for a in leeftijden if "18" in a.naam), leeftijden[0] if leeftijden else None)

    dev_android = next((d for d in toestellen if "android" in d.naam.lower() and "smartphone" in d.naam.lower()), toestellen[0] if toestellen else None)
    dev_iphone = next((d for d in toestellen if "iphone" in d.naam.lower()), toestellen[min(1, len(toestellen)-1)] if toestellen else None)
    dev_tablet = next((d for d in toestellen if "tablet" in d.naam.lower() or "ipad" in d.naam.lower()), toestellen[-1] if toestellen else None)
    dev_laptop = next((d for d in toestellen if "laptop" in d.naam.lower() or "windows" in d.naam.lower()), toestellen[0] if toestellen else None)

    deelnemers_data = [
        ("Maria Wouters", "1000", age_60_plus, dev_android),
        ("Jean-Pierre Van Damme", "1840", age_60_plus, dev_iphone),
        ("Gerda De Smet", "1840", age_60_plus, dev_tablet),
        ("Albert Claes", "1840", age_60_plus, dev_iphone),
        ("Monique Peeters", "1840", age_31_60, dev_laptop),
        ("Willy Jacobs", "2800", age_60_plus, dev_android),
        ("Rita Maes", "1840", age_31_60, dev_android),
        ("Marc Willems", "9000", age_18_30, dev_laptop)
    ]
    deelnemers = []
    for naam, pcode, age, dev in deelnemers_data:
        dn = Deelnemer(
            naam=naam,
            postcode=pcode,
            leeftijdscategorie_id=age.id if age else None,
            toestel_id=dev.id if dev else None,
            actief=True,
            organisatie_id=org_id
        )
        db.session.add(dn)
        deelnemers.append(dn)
    db.session.commit()

    # 4. Agenda-items (verleden en toekomst)
    vandaag = date.today()
    dd_luc = next((d for d in digidokters if "Luc" in d.naam), digidokters[0])
    dd_sophie = next((d for d in digidokters if "Sophie" in d.naam), digidokters[min(1, len(digidokters)-1)])
    dd_katrien = next((d for d in digidokters if "Katrien" in d.naam), digidokters[-1])
    dd_medewerker = next((d for d in digidokters if "Medewerker" in d.naam), digidokters[0])

    # Sessie 1: 3 weken geleden (Spreekuur)
    agenda_1 = AgendaItem(
        datum=vandaag - timedelta(days=21),
        uur_van="14:00",
        uur_tot="17:00",
        type_id=type_spreekuur.id,
        locatie_id=loc_bib.id,
        omschrijving="Wekelijks open inloopspreekuur in de hoofdbibliotheek.",
        organisatie_id=org_id
    )
    agenda_1.digidokters.extend([dd_luc, dd_sophie])
    db.session.add(agenda_1)

    # Sessie 2: 2 weken geleden (Digicafé)
    agenda_2 = AgendaItem(
        datum=vandaag - timedelta(days=14),
        uur_van="10:00",
        uur_tot="12:00",
        type_id=type_digicafe.id,
        locatie_id=loc_ldc.id,
        omschrijving="Themasessie: Veilig online met Itsme & tweestapsverificatie.",
        organisatie_id=org_id
    )
    agenda_2.digidokters.extend([dd_katrien, dd_medewerker])
    db.session.add(agenda_2)

    # Sessie 3: 7 dagen geleden (Workshop met deelnemers)
    agenda_3 = AgendaItem(
        datum=vandaag - timedelta(days=7),
        uur_van="14:00",
        uur_tot="16:30",
        type_id=type_workshop.id,
        locatie_id=loc_bib.id,
        omschrijving="Praktijkworkshop: Slimme tips voor Android & iPhone.",
        organisatie_id=org_id,
        max_deelnemers=10
    )
    agenda_3.digidokters.extend([dd_luc, dd_medewerker])
    agenda_3.deelnemers.extend(deelnemers)  # 8 deelnemers op max 10
    db.session.add(agenda_3)

    # Sessie 4: 2 dagen geleden (Inloop)
    agenda_4 = AgendaItem(
        datum=vandaag - timedelta(days=2),
        uur_van="14:00",
        uur_tot="17:00",
        type_id=type_spreekuur.id,
        locatie_id=loc_soc.id,
        omschrijving="Inloopmoment in het Sociaal Huis.",
        organisatie_id=org_id
    )
    agenda_4.digidokters.extend([dd_sophie, dd_katrien])
    db.session.add(agenda_4)

    # Sessie 5: Binnen 5 dagen (Toekomst)
    agenda_5 = AgendaItem(
        datum=vandaag + timedelta(days=5),
        uur_van="14:00",
        uur_tot="17:00",
        type_id=type_spreekuur.id,
        locatie_id=loc_bib.id,
        omschrijving="Vrije inloop Digidokters met laptop en smartphone.",
        organisatie_id=org_id
    )
    agenda_5.digidokters.extend([dd_luc, dd_medewerker])
    db.session.add(agenda_5)

    # Sessie 6: Binnen 12 dagen (Toekomstig Digicafé)
    agenda_6 = AgendaItem(
        datum=vandaag + timedelta(days=12),
        uur_van="10:00",
        uur_tot="12:00",
        type_id=type_digicafe.id,
        locatie_id=loc_ldc.id,
        omschrijving="Themasessie: Foto's en back-up in de Cloud.",
        organisatie_id=org_id
    )
    agenda_6.digidokters.extend([dd_katrien, dd_sophie])
    db.session.add(agenda_6)

    # Sessie 7: Binnen 20 dagen (Toekomstige workshop)
    agenda_7 = AgendaItem(
        datum=vandaag + timedelta(days=20),
        uur_van="14:00",
        uur_tot="16:30",
        type_id=type_workshop.id,
        locatie_id=loc_bib.id,
        omschrijving="Workshop: Online overheidsdiensten & Mijn Burgerprofiel.",
        organisatie_id=org_id,
        max_deelnemers=12
    )
    agenda_7.digidokters.extend([dd_luc, dd_sophie])
    agenda_7.deelnemers.extend(deelnemers[:4])  # 4 al ingeschreven
    db.session.add(agenda_7)

    db.session.commit()

    # 5. Evaluatieformulier en voorbeeldreacties voor Digicafé
    from routes.evaluations import get_or_create_evaluation_form
    eval_form = get_or_create_evaluation_form(type_digicafe.id, org_id)
    if eval_form and eval_form.vragen:
        vragen = eval_form.vragen
        v1 = vragen[0]
        v2 = vragen[1] if len(vragen) > 1 else None

        antwoorden_1 = {str(v1.id): "Heel veel"}
        if v2:
            antwoorden_1[str(v2.id)] = "Zeer duidelijke uitleg en veel geduld, top!"

        resp_1 = EvaluationResponse(
            organisatie_id=org_id,
            agenda_item_id=agenda_2.id,
            form_id=eval_form.id,
            digidokter_id=dd_katrien.id,
            antwoorden=antwoorden_1
        )
        db.session.add(resp_1)

        antwoorden_2 = {str(v1.id): "Veel"}
        if v2:
            antwoorden_2[str(v2.id)] = "Handige tips gekregen over itsme en tweestapsverificatie."

        resp_2 = EvaluationResponse(
            organisatie_id=org_id,
            agenda_item_id=agenda_2.id,
            form_id=eval_form.id,
            digidokter_id=dd_medewerker.id,
            antwoorden=antwoorden_2
        )
        db.session.add(resp_2)
        db.session.commit()

    # 6. Registraties (Consultaties)
    herkomsten = Herkomst.query.filter_by(organisatie_id=org_id, actief=True).all()
    genders = GenderIdentity.query.filter_by(organisatie_id=org_id, actief=True).all()
    resultaten = Resultaat.query.filter_by(organisatie_id=org_id, actief=True).all()

    hk_mond = next((h for h in herkomsten if "mond" in h.naam.lower()), herkomsten[0] if herkomsten else None)
    hk_web = next((h for h in herkomsten if "web" in h.naam.lower()), herkomsten[min(1, len(herkomsten)-1)] if herkomsten else None)
    hk_blad = next((h for h in herkomsten if "blad" in h.naam.lower() or "affiche" in h.naam.lower()), herkomsten[-1] if herkomsten else None)

    g_vrouw = next((g for g in genders if "vrouw" in g.naam.lower()), genders[0] if genders else None)
    g_man = next((g for g in genders if "man" in g.naam.lower() and "vrouw" not in g.naam.lower()), genders[min(1, len(genders)-1)] if genders else None)

    res_beantwoord = next((r for r in resultaten if "beantwoord" in r.omschrijving.lower()), resultaten[0] if resultaten else None)
    res_terug = next((r for r in resultaten if "terug" in r.omschrijving.lower()), resultaten[min(1, len(resultaten)-1)] if resultaten else None)
    res_doorverwezen = next((r for r in resultaten if "doorverwezen" in r.omschrijving.lower()), resultaten[-1] if resultaten else None)

    q_cats = QuestionCategory.query.filter_by(actief=True).all()
    cat_itsme = next((c for c in q_cats if "itsme" in c.naam.lower()), None)
    cat_sec = next((c for c in q_cats if "veiligheid" in c.naam.lower()), None)
    cat_comm = next((c for c in q_cats if "communicatie" in c.naam.lower()), None)
    cat_media = next((c for c in q_cats if "media" in c.naam.lower() or "mobiliteit" in c.naam.lower()), None)
    cat_storage = next((c for c in q_cats if "foto" in c.naam.lower() or "opslag" in c.naam.lower()), None)

    demo_consultaties = [
        {
            "offset": 21,
            "client": "Mevr. Van Aerschot",
            "gender": g_vrouw,
            "age": age_60_plus,
            "dev": dev_android,
            "doc": dd_sophie,
            "loc": loc_bib,
            "new": True,
            "origin": hk_blad,
            "res": res_beantwoord,
            "cat": cat_itsme,
            "topic": "Itsme app opnieuw activeren na wisselen van smartphone.\n\nOplossing: Samen Itsme geactiveerd met eID en kaartlezer via de computer. Nieuwe 5-cijferige pincode ingesteld op het toestel."
        },
        {
            "offset": 21,
            "client": "Dhr. Goossens",
            "gender": g_man,
            "age": age_60_plus,
            "dev": dev_laptop,
            "doc": dd_luc,
            "loc": loc_bib,
            "new": False,
            "origin": hk_mond,
            "res": res_beantwoord,
            "cat": cat_storage,
            "topic": "Foto's overzetten van smartphone naar Windows laptop via USB kabel.\n\nOplossing: MTP bestandsoverdracht getoond en een overzichtelijke map 'Vakantiefoto's' aangemaakt in de documenten."
        },
        {
            "offset": 21,
            "client": "Dhr. Vermeulen",
            "gender": g_man,
            "age": age_31_60,
            "dev": dev_iphone,
            "doc": dd_sophie,
            "loc": loc_bib,
            "new": True,
            "origin": hk_web,
            "res": res_beantwoord,
            "cat": cat_sec,
            "topic": "Verdachte e-mail ontvangen zogezegd van bank met vraag om kaart te vervangen.\n\nOplossing: Phishing herkend en uitgelegd. E-mail doorgestuurd naar verdacht@safeonweb.be en afzender geblokkeerd."
        },
        {
            "offset": 14,
            "client": "Mevr. Jacobs",
            "gender": g_vrouw,
            "age": age_60_plus,
            "dev": dev_android,
            "doc": dd_katrien,
            "loc": loc_ldc,
            "new": False,
            "origin": hk_mond,
            "res": res_beantwoord,
            "cat": cat_comm,
            "topic": "WhatsApp wekelijkse back-up naar Google Drive instellen.\n\nOplossing: Automatische back-up geactiveerd via wifi en opslagruimte gecontroleerd."
        },
        {
            "offset": 14,
            "client": "Dhr. De Bruyn",
            "gender": g_man,
            "age": age_60_plus,
            "dev": dev_iphone,
            "doc": dd_medewerker,
            "loc": loc_ldc,
            "new": True,
            "origin": hk_blad,
            "res": res_beantwoord,
            "cat": cat_media,
            "topic": "NMBS applicatie installeren en seniorenticket aankopen.\n\nOplossing: Account aangemaakt, favoriete traject ingesteld en testticket aangekocht via Payconiq."
        },
        {
            "offset": 14,
            "client": "Mevr. Mertens",
            "gender": g_vrouw,
            "age": age_31_60,
            "dev": dev_laptop,
            "doc": dd_katrien,
            "loc": loc_ldc,
            "new": False,
            "origin": hk_web,
            "res": res_beantwoord,
            "cat": cat_itsme,
            "topic": "eBox en Mijn Burgerprofiel raadplegen voor attest gezinssamenstelling.\n\nOplossing: Ingelogd met Itsme, attest gedownload en e-mailnotificaties ingeschakeld."
        },
        {
            "offset": 7,
            "client": "Mevr. Claes",
            "gender": g_vrouw,
            "age": age_60_plus,
            "dev": dev_tablet,
            "doc": dd_luc,
            "loc": loc_bib,
            "new": False,
            "origin": hk_mond,
            "res": res_beantwoord,
            "cat": cat_comm,
            "topic": "Videobellen via WhatsApp met kleinkinderen in het buitenland.\n\nOplossing: Luidspreker en microfoonrechten gecorrigeerd in instellingen en testoproep uitgevoerd."
        },
        {
            "offset": 7,
            "client": "Dhr. Wouters",
            "gender": g_man,
            "age": age_60_plus,
            "dev": dev_android,
            "doc": dd_medewerker,
            "loc": loc_bib,
            "new": True,
            "origin": hk_blad,
            "res": res_doorverwezen,
            "cat": cat_sec,
            "topic": "Batterij smartphone bolt op en toestel wordt heet bij opladen.\n\nOplossing: Dringend geadviseerd het toestel niet meer te gebruiken wegens fysiek defect aan de batterij; doorverwezen naar erkend herstelpunt."
        },
        {
            "offset": 7,
            "client": "Dhr. Janssens",
            "gender": g_man,
            "age": age_18_30,
            "dev": dev_laptop,
            "doc": dd_luc,
            "loc": loc_bib,
            "new": True,
            "origin": hk_web,
            "res": res_beantwoord,
            "cat": cat_sec,
            "topic": "Wachtwoordkluis Bitwarden instellen en tweestapsverificatie beveiligen.\n\nOplossing: Browser-extensie geïnstalleerd, master password geconfigureerd en herstelcode genoteerd."
        },
        {
            "offset": 2,
            "client": "Mevr. Smet",
            "gender": g_vrouw,
            "age": age_60_plus,
            "dev": dev_android,
            "doc": dd_sophie,
            "loc": loc_soc,
            "new": False,
            "origin": hk_mond,
            "res": res_beantwoord,
            "cat": cat_storage,
            "topic": "Melding 'Opslagruimte bijna vol' door WhatsApp video's.\n\nOplossing: Grote doorgestuurde videobestanden gewist en automatische media-download uitgeschakeld."
        },
        {
            "offset": 2,
            "client": "Dhr. Pauwels",
            "gender": g_man,
            "age": age_60_plus,
            "dev": dev_iphone,
            "doc": dd_katrien,
            "loc": loc_soc,
            "new": True,
            "origin": hk_blad,
            "res": res_beantwoord,
            "cat": cat_sec,
            "topic": "Spam-oproepen van buitenlandse nummers blokkeren.\n\nOplossing: 'Houd onbekende bellers stil' ingeschakeld op iPhone en nummers toegevoegd aan blokkeerlijst."
        },
        {
            "offset": 2,
            "client": "Mevr. Hendrickx",
            "gender": g_vrouw,
            "age": age_31_60,
            "dev": dev_tablet,
            "doc": dd_sophie,
            "loc": loc_soc,
            "new": False,
            "origin": hk_web,
            "res": res_terug,
            "cat": cat_itsme,
            "topic": "Doccle account koppelen met ziekenfonds.\n\nOplossing: Eerste stap gezet, bezoeker brengt volgende sessie de activatiecode van het ziekenfonds mee."
        }
    ]

    jaar_str = str(vandaag.year)
    for idx, c_data in enumerate(demo_consultaties, start=1):
        reg_nr = f"DEMO-{jaar_str}-{idx:04d}"
        c_datum = vandaag - timedelta(days=c_data["offset"])
        reg = Registration(
            registratienummer=reg_nr,
            datum=c_datum,
            client=c_data["client"],
            digidokter_id=c_data["doc"].id,
            nieuwe_klant=c_data["new"],
            herkomst_id=c_data["origin"].id if c_data["origin"] else None,
            gender_identity_id=c_data["gender"].id if c_data["gender"] else None,
            onderwerp=c_data["topic"],
            resultaat_id=c_data["res"].id if c_data["res"] else None,
            leeftijdscategorie_id=c_data["age"].id if c_data["age"] else leeftijden[0].id,
            toestel_id=c_data["dev"].id if c_data["dev"] else toestellen[0].id,
            locatie_id=c_data["loc"].id if c_data["loc"] else locaties[0].id,
            aangemaakt_door_id=medewerker_user.id if medewerker_user else None,
            organisatie_id=org_id
        )
        db.session.add(reg)
        db.session.flush()

        # Classificatie
        if c_data.get("cat"):
            qc = QuestionClassification(
                registration_id=reg.id,
                category_id=c_data["cat"].id,
                zekerheid=0.95,
                toelichting="Geclassificeerd voor demonstratiedoeleinden.",
                model_naam="gemini-1.5-flash",
                is_handmatig_aangepast=False
            )
            db.session.add(qc)

    # 7. Documenten & Folders
    uploader_id = beheerder_user.id if beheerder_user else (medewerker_user.id if medewerker_user else None)
    folder = Folder(
        naam="Handleidingen & Stappenplannen",
        organisatie_id=org_id,
        aangemaakt_door_id=uploader_id
    )
    db.session.add(folder)
    db.session.flush()

    tekst = "Stappenplan Itsme Activeren:\n1. Download de Itsme app via App Store of Google Play.\n2. Open de app en voer uw mobiel nummer in.\n3. Ga naar itsme.be op de pc en kies 'Activeer met eID'.\n4. Volg de stappen op het scherm en bevestig op uw smartphone."
    doc = Document(
        bestandsnaam="Stappenplan_Itsme_en_Burgerprofiel.txt",
        omschrijving="Handleiding voor activatie van Itsme en Burgerprofiel",
        type="txt",
        mime_type="text/plain",
        bestandsgrootte=len(tekst.encode('utf-8')),
        inhoud=tekst.encode('utf-8'),
        tekst_inhoud=tekst,
        map_id=folder.id,
        organisatie_id=org_id,
        aangemaakt_door_id=uploader_id
    )
    db.session.add(doc)

    # 8. Feedback item
    fb_user_id = medewerker_user.id if medewerker_user else (beheerder_user.id if beheerder_user else None)
    fb = FeedbackItem(
        onderwerp="Tip: Extra leesbrillen voorzien aan het onthaal",
        beschrijving="Soms vergeten senioren hun leesbril bij een smartphone-sessie. Een setje goedkope leesbrillen zou erg handig zijn.",
        type="voorstel",
        is_afgesloten=False,
        organisatie_id=org_id,
        user_id=fb_user_id
    )
    db.session.add(fb)
    db.session.commit()


def reset_demo_organisation():
    """Volledige reset van de Demo-organisatie naar de standaard blauwdruk."""
    # 1. Zorg dat de Demo organisatie bestaat
    demo_org = get_or_create_demo_organisation()
    org_id = demo_org.id

    # 2. Verwijder alle bestaande data
    clean_demo_organisation_data(org_id)

    # 3. Seed de standaard stamgegevens (gekopieerd van Sjabloon)
    seed_organisatie_defaults(org_id)

    # 4. Zorg voor de demo gebruikers met paswoord 'digidokters'
    demo_users = seed_demo_users(org_id)

    # 5. Genereer realistische seed data
    seed_demo_data(org_id, demo_users)

    return demo_org
